"""Resolve person names in questions — clarify close typos, don't guess quietly.

"May eye prescription" must not answer with Maya's glasses. If May isn't a
known name but Maya is close, ask. If nothing is close, say we don't know who
that is — with no document citations.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from cogdex.dates import plausible_dates
from cogdex.memory.semantic import (
    _ID_DOCUMENT,
    _IDENTITY_PRIMARY,
    _RELATION_WORDS,
    _labeled_field,
    filename_first_name,
    identity_score,
    is_relation_question,
    person_tokens,
    relation_owners,
)

CLARIFY_PREFIX = "Did you mean"
WHOSE_PREFIX = "Whose"
_MONTHS = frozenset({
    "jan", "january", "feb", "february", "mar", "march", "apr", "april",
    "may", "jun", "june", "jul", "july", "aug", "august",
    "sep", "sept", "september", "oct", "october", "nov", "november",
    "dec", "december",
})
_PERSON_ASK = re.compile(
    r"'s\b|\b(?:who|whose|passport|visa|licence|license|birthday|dob|"
    r"prescription|glasses|ssn|spouse|wife|husband|son|daughter)\b",
    re.IGNORECASE,
)
_SELF = re.compile(r"\b(?:my|our)\b", re.IGNORECASE)
# (question marker, spoken kind, how to spot matching files)
_OWN_DOCUMENT = (
    (re.compile(r"\bpassports?\b", re.IGNORECASE), "passport", re.compile(r"passport", re.I)),
    (
        re.compile(r"\bvisas?\b|\bh-?1b\b", re.IGNORECASE),
        "visa",
        re.compile(r"\bvisa\b|h-?1b|nonimmigrant", re.I),
    ),
    (
        re.compile(r"driver'?s?\s*licen[cs]e|\bD\.?L\b", re.IGNORECASE),
        "driver's licence",
        re.compile(r"driver|licen[cs]e", re.I),
    ),
    (
        re.compile(r"\bsocial\s+security\b(?!\s+(?:benefit|income|statement|office|tax|wage))|\bssn\b", re.IGNORECASE),
        "Social Security number",
        re.compile(r"social[\W_]*security[\W_]*card|social security number\s*:|(?<![a-z])ssn(?![a-z])", re.IGNORECASE),
    ),
)


# Filename pieces that name a document kind, not a person. Without this,
# Sam_Pay_Stub makes "Pay" a known name and "how is your day" asks "Did you mean Pay?"
_FILENAME_NOT_A_NAME = frozenset({
    "pay", "stub", "passport", "visa", "licence", "license", "driver", "drivers",
    "insurance", "card", "statement", "receipt", "bill", "lease", "deed", "tax",
    "travel", "history", "immunization", "immunizations", "prescription", "glasses",
    "report", "registration", "vehicle", "mortgage", "checking", "utilities",
    "electric", "water", "health", "dental", "vision", "ssn", "wages", "notice",
    "approval", "petition", "details", "record", "records", "scan", "photo",
    "mock", "library", "label", "kind", "note", "fictional",
    "img", "image", "dsc", "pxl", "screenshot", "copy", "doc", "document", "file", "page", "front", "back",
    "new", "old", "final", "signed", "auto", "car", "home", "bank", "credit", "green", "global", "medicare",
    "cable", "utility", "internet", "phone", "offer", "letter", "hotel", "boarding", "pass", "labs", "lab",
    "social", "security", "blood", "type",
    "vaccines", "diploma", "jury", "property", "health", "birth", "cert", "certificate", "marriage",
    "naturalization", "uscis", "ead", "pasaporte", "passeport", "reisepass", "licencia", "statements",
})


def known_given_names(documents: dict[str, str]) -> set[str]:
    """Given names and filename name parts from the index."""
    found: set[str] = set()
    for path, text in documents.items():
        for label in (
            r"Given names?",
            r"Full name",
            r"(?:Legal )?Name",
            r"Patient",
        ):
            value = _labeled_field(text, label)
            if not value:
                continue
            parts = [p for p in re.split(r"[^A-Za-z]+", value) if len(p) >= 3]
            if parts:
                found.add(parts[0].casefold())
        for part in re.split(r"[^A-Za-z]+|(?<=[a-z])(?=[A-Z])", Path(path).stem):
            if len(part) >= 3 and part.casefold() not in _FILENAME_NOT_A_NAME:
                # First name only. Arjun_Dominic_Passport does not make Dominic known.
                found.add(part.casefold())
                break
    return found


def _edit_distance(left: str, right: str) -> int:
    if left == right:
        return 0
    if not left or not right:
        return max(len(left), len(right))
    if abs(len(left) - len(right)) > 2:
        return 99
    prev = list(range(len(right) + 1))
    for i, a in enumerate(left, start=1):
        curr = [i]
        for j, b in enumerate(right, start=1):
            curr.append(
                min(
                    prev[j] + 1,
                    curr[j - 1] + 1,
                    prev[j - 1] + (0 if a == b else 1),
                )
            )
        prev = curr
    return prev[-1]


def close_names(token: str, known: set[str]) -> list[str]:
    """Names that look like a mistype of ``token``, title-cased.

    Prefer a short prefix extension (May → Maya) over a one-edit neighbour
    from a filename stem (May → Pay stub).
    """
    needle = token.casefold()
    if needle in known:
        return []
    prefix_hits: list[str] = []
    edit_hits: list[str] = []
    for name in known:
        if name == needle or len(needle) < 3:
            continue
        if name.startswith(needle) and len(name) <= len(needle) + 2:
            prefix_hits.append(name)
        # Three-letter edits are too loose: day↔pay, may↔pay, sam↔say.
        elif len(needle) >= 4 and _edit_distance(needle, name) == 1:
            edit_hits.append(name)
    hits = sorted(set(prefix_hits or edit_hits), key=lambda n: (len(n), n))
    return [h[:1].upper() + h[1:] for h in hits[:3]]


def exact_person_known(token: str, known: set[str]) -> bool:
    return token.casefold() in known


def _month_usage(token: str, question: str) -> bool:
    if token.casefold() not in _MONTHS:
        return False
    return bool(
        re.search(
            rf"\b(?:in|on|of|by|before|after|until|through)\s+{re.escape(token)}\b"
            rf"|\b{re.escape(token)}\s+\d{{4}}\b",
            question,
            re.IGNORECASE,
        )
    )


def _name_stems(token: str) -> list[str]:
    """Token plus a simple possessive/plural stem (Kevins → kevin)."""
    fold = token.casefold()
    stems = [fold]
    if fold.endswith("'s") and len(fold) > 5:
        stems.append(fold[:-2])
    elif fold.endswith("s") and len(fold) > 4 and not fold.endswith("ss"):
        stems.append(fold[:-1])
    return stems


_ABOUT_A_PERSON = re.compile(
    r"\s+(?:eye|eyes|glasses|prescription|passport|visa|licen[cs]e|driver'?s?|"
    r"birthday|dob|ssn|social|age|birth)\b",
    re.IGNORECASE,
)


def _used_as_name(token: str, question: str) -> bool:
    """True when the question uses ``token`` the way people write a name.

    "Zorp's passport", "jevins SSN", "May eye prescription", or capitalised
    mid-sentence. "When was Sam's passport issued?" uses "issued" as a word.
    """
    for match in re.finditer(rf"\b{re.escape(token)}s?\b", question, re.IGNORECASE):
        after = question[match.end():]
        if re.match(r"['’]s\b", after) or _ABOUT_A_PERSON.match(after):
            return True
        before = question[: match.start()].rstrip()
        # "the EIN on Dev's W-2" is an abbreviation, not somebody called Ein.
        if match.group(0).isupper() and not question.isupper():
            continue
        if match.group(0)[0].isupper() and before and not before.endswith((".", "?", "!")):
            return True
    return False


def memory_subjects_as_names(subjects: list[str] | None) -> set[str]:
    """Given-name tokens from episodic memory subjects (e.g. ``Kevin``)."""
    found: set[str] = set()
    for subject in subjects or []:
        for part in re.split(r"[^A-Za-z]+", subject):
            if len(part) >= 3:
                found.add(part.casefold())
                break
    return found


def clarify_or_unknown(
    question: str,
    documents: dict[str, str],
    memory_subjects: list[str] | None = None,
) -> str | None:
    """Ask about a close name, or say the person isn't known. None = proceed.

    People known only from saved memory (not documents) still count — otherwise
    "whats Kevins ssn?" refuses someone whose SSN is in Memory.
    """
    tokens = person_tokens(question)
    if not tokens:
        return None
    known = known_given_names(documents) | memory_subjects_as_names(memory_subjects)
    if not known:
        return None

    # "net pay", "Hill Country Hardware": words the documents print are what the
    # question is about, not a mistyped name. Months stay in play so "May eye
    # prescription" still asks about Maya.
    vocabulary = {word for text in documents.values() for word in re.findall(r"[a-z]+", text.lower())}

    close_hits: list[str] = []
    hard_unknown: list[str] = []
    for token in tokens:
        if _month_usage(token, question):
            continue
        # "Dev's wife's passport" names Dev; "wife" is not a person's name.
        if any(stem in _RELATION_WORDS for stem in _name_stems(token)):
            continue
        # Exact match, or "Kevins" when Kevin is known.
        if any(exact_person_known(stem, known) for stem in _name_stems(token)):
            continue
        # person_tokens also offers "utilitie" for "Utilities"; judge the word as typed.
        if token.casefold() not in _MONTHS and any(
            stem in vocabulary for stem in [*_name_stems(token), token.casefold() + "s"]
        ):
            continue
        if not _used_as_name(token, question):
            continue
        close = close_names(token, known)
        if close:
            close_hits.extend(close)
        elif (
            _PERSON_ASK.search(question)
            and len(token) >= 3
            and token.casefold() not in _MONTHS
        ):
            hard_unknown.append(token)

    unique = list(dict.fromkeys(close_hits))
    if unique:
        if len(unique) == 1:
            return f"{CLARIFY_PREFIX} {unique[0]}?"
        if len(unique) == 2:
            return f"{CLARIFY_PREFIX} {unique[0]} or {unique[1]}?"
        return f"{CLARIFY_PREFIX} {', '.join(unique[:-1])}, or {unique[-1]}?"

    if hard_unknown:
        who = hard_unknown[0][:1].upper() + hard_unknown[0][1:]
        return f"I don't know who {who} is."
    return None


def rewrite_with_suggestion(question: str, suggestion: str, prior_question: str) -> str:
    """Put the confirmed name into the prior question.

    Match against surface words in the prior ask (``jevins``), not only stemmed
    tokens (``jevin``), so ``\\bjevin\\b`` cannot miss the real spelling.
    """
    known = {suggestion.casefold()}
    for match in re.finditer(r"[A-Za-z']{3,}", prior_question):
        word = match.group(0)
        stems = _name_stems(word)
        if not any(
            exact_person_known(stem, known) or close_names(stem, known)
            for stem in stems
        ):
            continue
        repl = suggestion
        fold = word.casefold()
        # "jevins" / "Kevins" was a possessive — keep Kevin's in the rewrite.
        if fold.endswith("'s"):
            repl = f"{suggestion}'s"
        elif (
            fold.endswith("s")
            and not fold.endswith("ss")
            and fold != suggestion.casefold()
            and fold[:-1] in {s for s in stems}
        ):
            repl = f"{suggestion}'s"
        return prior_question[: match.start()] + repl + prior_question[match.end() :]
    return prior_question


_CONFIRM = re.compile(r"yes|yeah|yep|yup|correct|right", re.IGNORECASE)
_NOT_A_NAME = frozenset({
    "what", "why", "how", "who", "where", "when", "which", "whom",
    "fix", "it", "this", "that", "ok", "okay", "no", "nope", "nah",
    "help", "please", "stop", "wait", "huh", "hm", "hmm", "again",
})


def _document_holder(path: str, text: str) -> str | None:
    """Short display name for the person a document is primarily about."""
    full = _labeled_field(text, r"Full name")
    if full:
        parts = [p for p in re.split(r"[^A-Za-z]+", full) if p]
        if parts:
            return parts[0][:1].upper() + parts[0][1:].lower()
    given = _labeled_field(text, r"Given names?")
    if given:
        parts = [p for p in re.split(r"[^A-Za-z]+", given) if p]
        if parts:
            return parts[0][:1].upper() + parts[0][1:].lower()
    # "LeoJames_Rivera" is Leo, not "Leojames".
    for part in re.split(r"[^A-Za-z]+|(?<=[a-z])(?=[A-Z])", Path(path).stem):
        if len(part) >= 3 and part.casefold() not in _FILENAME_NOT_A_NAME:
            return part[:1].upper() + part[1:].lower()
    return None


def _join_names(names: list[str]) -> str:
    if len(names) <= 2:
        return " or ".join(names)
    return ", ".join(names[:-1]) + f", or {names[-1]}"


def clarify_whose(question: str, documents: dict[str, str]) -> str | None:
    """When \"my passport\" could be several people's, ask whose — do not guess.

    Household indexes often hold a parent's and a child's passport. \"My\" has no
    person token, so retrieval returns both and the model picks one at random.
    """
    if not _SELF.search(question) or set(person_tokens(question)) - {"social", "security"}:
        return None
    kind = None
    match = None
    for ask, label, file_match in _OWN_DOCUMENT:
        if ask.search(question):
            kind, match = label, file_match
            break
    if not kind or match is None:
        return None

    holders: list[str] = []
    seen: set[str] = set()
    for path, text in documents.items():
        if not _document_matches_kind(path, text, kind, match):
            continue
        name = _document_holder(path, text)
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        holders.append(name)
    if len(holders) < 2:
        return None
    return f"{WHOSE_PREFIX} {kind} — {_join_names(holders)}?"


def _document_matches_kind(
    path: str, text: str, kind: str, match: re.Pattern[str]
) -> bool:
    """True when this file is that kind of ID — not a catalogue that mentions it."""
    name = Path(path).name
    stem = Path(path).stem
    head = text[:1200]
    probe = f"{name}\n{head}"
    # Mock library indexes list every passport; they are not passports.
    if stem.upper() in {"INDEX", "00_INDEX"} or head.lower().startswith("label index"):
        return False
    # I-94 travel history reprints a passport number; it is not the passport.
    if re.search(r"travel\s*history|i-?94|view travel", probe, re.IGNORECASE):
        return False
    if kind == "passport":
        if re.search(r"passport", name, re.IGNORECASE):
            return True
        return bool(
            re.search(
                r"PASSPORT DETAILS|Passport number|Passport No\.?|P<[A-Z]{3}",
                head,
                re.IGNORECASE,
            )
        )
    if kind == "visa":
        if re.search(r"visa|h-?1b|i-?797", name, re.IGNORECASE):
            return True
        return bool(re.search(r"\bvisa\b|h-?1b|nonimmigrant", head, re.IGNORECASE))
    if kind == "driver's licence":
        if re.search(r"licen[cs]e|driver", name, re.IGNORECASE):
            return True
        # Not the "mg/dL" on a lab report.
        return bool(re.search(r"driver\s*licen[cs]e|(?<!/)\bDL\b", head, re.IGNORECASE))
    return bool(match.search(probe))


def confirmed_whose_question(
    question: str, clarify_reply: str, prior_question: str
) -> str | None:
    """Rewrite \"my passport…\" with the name the user picked after a Whose ask."""
    if not clarify_reply.startswith(WHOSE_PREFIX):
        return None
    # "Whose passport — Arjun, Dominic, or Anika?"
    tail = clarify_reply.split("—", 1)[-1].strip().rstrip("?")
    options = [part.strip() for part in re.split(r",|\bor\b", tail) if part.strip()]
    if not options:
        return None
    text = question.strip()
    chosen = None
    # "yes" does not pick a person. The first name on the list is not "you".
    if _CONFIRM.fullmatch(text):
        return None
    else:
        words = text.split()
        if len(words) <= 3 and re.fullmatch(r"[A-Za-z][A-Za-z' -]+", text):
            fold = words[0].casefold()
            if fold in _NOT_A_NAME:
                return None
            for option in options:
                if fold == option.casefold() or option.casefold().startswith(fold):
                    chosen = option
                    break
            if chosen is None and words[0][0].isupper() and len(fold) >= 3:
                chosen = words[0][:1].upper() + words[0][1:].lower()
    if not chosen:
        return None
    replaced = _SELF.sub(f"{chosen}'s", prior_question, count=1)
    if replaced == prior_question:
        # "What's the DL number?" → "What's Leo's DL number?"
        replaced = re.sub(r"\bthe\b", f"{chosen}'s", prior_question, count=1, flags=re.IGNORECASE)
    if replaced == prior_question:
        return f"{chosen}'s {prior_question}"
    return replaced


# Capitalized words right before 's. "driver's" and "The number on Leo's" must not
# read as people called Driver and The.
_POSSESSIVE = re.compile(r"\b([A-Z][A-Za-z]+(?:[ \t]+[A-Z][A-Za-z]+)*)['\u2019]s\b")
_LEADING_WORDS = frozenset({
    "the", "on", "in", "for", "from", "per", "according", "yes", "and", "your", "their",
    "today", "yesterday", "tomorrow", "document",
})


def _possessive_first_names(answer: str) -> list[str]:
    """First name of each possessive: "Arjun Dominic's number" gives "arjun"."""
    skip = _MONTHS | _NOT_A_NAME | _LEADING_WORDS | _FILENAME_NOT_A_NAME
    names = []
    for match in _POSSESSIVE.finditer(answer):
        parts = [w.casefold() for w in match.group(1).split() if w.casefold() not in skip]
        if parts:
            names.append(parts[0])
    return names


def answer_about_someone_else(question: str, answer: str, documents: dict[str, str]) -> bool:
    """True when an ID answer names a different person than the question.

    "Whats Dominic's passport number" must not come back as "Arjun Dominic's
    passport number is …". Arjun's surname is Dominic, so a shared surname is
    not enough — the answer's first name has to be the person asked about.
    """
    known = known_given_names(documents)
    asked = [token for token in person_tokens(question) if token in known]
    if not asked or not _PERSON_ASK.search(question):
        return False
    # "Dylan's wife's passport" is rightly answered with her name.
    if is_relation_question(question):
        return False
    names = _possessive_first_names(answer)
    if not names:
        return False
    first = names[0]
    if first not in known:
        return False
    return first not in asked


def named_on_a_page(documents: dict[str, str]) -> set[str]:
    """First names a document prints for its holder. "Gym_Membership" names no Gym."""
    from cogdex import labelled

    found = set(_people_on_file(documents))
    for path, text in documents.items():
        page = labelled.read(path, text)
        if page and page.named:
            found |= page.holders
    return {name.casefold() for name in found if len(name) > 1}


def _people_on_file(documents: dict[str, str]) -> set[str]:
    """First names the index is sure are people, unlike known_given_names' "car"."""
    found = set()
    for path, text in documents.items():
        for label in (r"Given names?", r"Full name", r"Patient"):
            parts = re.findall(r"[A-Za-z]{3,}", _labeled_field(text, label) or "")
            if parts:
                found.add(parts[0].casefold())
        if _ID_DOCUMENT.search(Path(path).stem.replace("_", " ")):
            name = filename_first_name(path)
            if name:
                found.add(name.casefold())
    return found - _FILENAME_NOT_A_NAME


def _mentions(name: str, path: str, text: str, others: set[str]) -> bool:
    """True when a document names this person, not a child surnamed after them."""
    if (filename_first_name(path) or "").casefold() == name:
        return True
    for match in re.finditer(rf"\b{re.escape(name)}\b", text, re.IGNORECASE):
        before = re.search(r"([A-Za-z]+)\s*:?\s*$", text[: match.start()])
        after = re.match(r"\s*,\s*([A-Za-z]+)", text[match.end():])
        if before and before.group(1).casefold() in others | {"surname"}:
            continue
        if after and after.group(1).casefold() in others:
            continue
        return True
    return False


def cites_only_other_people(
    question: str, citations: list[str], documents: dict[str, str]
) -> bool:
    """True when every cited file is about someone else and never names who was asked.

    "What is Anika's W-2 income?" was answered from Dev's W-2, the only one on file.
    """
    if not citations or is_relation_question(question):
        return False
    known = _people_on_file(documents)
    asked = {token for token in person_tokens(question) if token in known}
    if not asked:
        return False
    cited = [(p, t) for p, t in documents.items() if Path(p).name in citations]
    others = known - asked
    return bool(cited) and all(
        not any(_mentions(name, path, text, others) for name in asked)
        and any(_mentions(name, path, text, known - {name}) for name in others)
        for path, text in cited
    )


def _stated(answer: str, question: str) -> list[str]:
    """The value an answer gives: "O positive" in "Mia's blood type is **O positive**."."""
    text = answer.strip()
    values = re.findall(r"\*\*([^*\n]{2,60})\*\*", text)
    if "\n" not in text:
        # Two characters or more, so the stars of "***-**-2291" stay.
        plain = re.sub(r"\*\*([^*\n]{2,})\*\*", r"\1", text)
        last = re.split(r"\s(?:is|was|are)\s(?:an?\s|the\s)?", plain)[-1]
        # "…, which is today" gives no value.
        if re.search(r"[A-Z\d]", last):
            values.append(last)
    asked = {word.casefold() for word in re.findall(r"\w+", question)} | {"yes", "no"}
    return [
        value
        for found in values
        if len(value := found.strip(" .,:;")) <= 60
        and any(word.casefold() not in asked for word in re.findall(r"\w+", value))
    ]


_MONEY = re.compile(r"\$[ \t]?(\d[\d,]*(?:\.\d{2})?)(?![\d,]*\d)")


def somebody_elses_amount(question: str, answer: str, documents: dict[str, str]) -> bool:
    """Leo's "$25,000" given as Omar's coverage: Omar's own policy prints no such amount.

    An amount on a page that names nobody, such as a bill, is not refused.
    """
    if is_relation_question(question):
        return False
    known = named_on_a_page(documents)
    asked = {token.casefold() for token in person_tokens(question)} & known
    given = {amount.replace(",", "").removesuffix(".00") for amount in _MONEY.findall(answer)}
    if len(asked) != 1 or not given:
        return False
    name = next(iter(asked))
    others = known - asked
    held_by_others = False
    for path, text in documents.items():
        printed = {
            amount.replace(",", "").removesuffix(".00") for amount in re.findall(r"\d[\d,]*(?:\.\d{2})?", text)
        }
        if not given & printed:
            continue
        if _mentions(name, path, text, others) or not any(_mentions(n, path, text, known - {n}) for n in others):
            return False
        held_by_others = True
    return held_by_others


def printed_only_for_others(question: str, answer: str, documents: dict[str, str]) -> bool:
    """True when the value given is printed, but only in other people's documents.

    Checked against every document, not the ones cited. Asked for Leo's Social
    Security number, the model gave the "***-**-2291" on Sam's card. A masked number
    ties to no file, so checks that start from the citation had nothing to look at.
    """
    for value in _stated(answer, question):
        spaced = r"\s+".join(re.escape(part) for part in value.split())
        printed = re.compile(rf"(?<!\w){spaced}(?!\w)", re.IGNORECASE)
        # "12 September 2028" is printed "09/12/2028", on somebody else's licence.
        days = set(plausible_dates(value))
        # "It expired 5 days ago (today is 31 December)": today is nobody's detail, though a permit may end on it.
        if date.today() in days:
            continue
        files = [
            Path(path).name
            for path, text in documents.items()
            if printed.search(text) or days and days <= set(plausible_dates(text))
        ]
        if files and cites_only_other_people(question, files, documents):
            return True
    return False


_YOURS = re.compile(r"^(?:Your|The)\b(?=[^\n]*\b(?:is|was|expires|are)\b)", re.IGNORECASE)
_PERSONAL_DETAIL = re.compile(
    r"\bsocial security\b|\bssn\b|\bblood (?:type|group)\b|\bpassport\b|\bvisa\b|"
    r"\blicen[cs]e\b|\bbirth\w*\b|\bprescription\b",
    re.IGNORECASE,
)
_HOLDER = r"Full name|Given names?|(?:Legal )?Name|Patient"


def name_whose_it_is(
    question: str, answer: str, citations: list[str], documents: dict[str, str]
) -> str:
    """Say "Mia's Social Security number is…", not "Your…", when it is read off Mia's card.

    Cogdex does not know which of the people on file is asking.
    """
    if (
        not _SELF.search(question)
        or not _PERSONAL_DETAIL.search(question)
        or is_relation_question(question)
        or set(person_tokens(question)) & _people_on_file(documents)
    ):
        return answer
    holders = set()
    for path, text in documents.items():
        if Path(path).name in citations:
            name = re.findall(r"[^\W\d_]{2,}", _labeled_field(text, _HOLDER) or "")
            holders.add(name[0].capitalize() if name else "")
    holder = holders.pop() if len(holders) == 1 else ""
    return _YOURS.sub(f"{holder}'s", answer, count=1) if holder else answer


_ID_DETAIL = re.compile(r"\b(?:number|no|expir\w*|valid|born|birthday|birth|dob|ssn)\b", re.IGNORECASE)


def relation_answered_with_own_id(
    question: str, citations: list[str], chunks: list[dict]
) -> bool:
    """True when "Dev's wife's passport number" was read off Dev's own passport."""
    owners = relation_owners(question)
    if not owners or not _ID_DETAIL.search(question):
        return False
    # "Dev's son Arjun's passport" says who; the other checks cover it.
    cited = [c for c in chunks if c.get("source_path") and Path(c["source_path"]).name in citations]
    ids = [c for c in cited if _ID_DOCUMENT.search(Path(c["source_path"]).stem.replace("_", " "))]
    return bool(ids) and len(ids) == len(cited) and all(
        identity_score(c.get("content", ""), sorted(owners), c["source_path"]) >= _IDENTITY_PRIMARY
        for c in ids
    )


_SPOUSE_FIELD = re.compile(
    r"^[^\S\n]*(?:Name of )?Spouse(?:'s name)?[^\S\n]*(?::|\n|[^\S\n]{2,}|\t)\s*([A-Za-z][A-Za-z .'-]+)",
    re.IGNORECASE | re.MULTILINE,
)
_COUPLE = re.compile(r"^([A-Z][A-Za-z .'-]+?) and ([A-Z][A-Za-z .'-]+?)[^\S\n]*$", re.MULTILINE)
_SPOUSE_ASK = re.compile(
    r"\b([A-Za-z]{3,}?)(?:['\u2019]s|s)\s+(?:wife|husband|spouse)(['\u2019]?s)?\b", re.IGNORECASE
)


def name_the_spouse(question: str, documents: dict[str, str]) -> str:
    """Turn "Dev's wife's passport" into "Anika's passport" when a document says so.

    Only a printed spouse field or a marriage certificate counts, and only when
    every one of them agrees. Otherwise the question is left as it was.
    """
    match = _SPOUSE_ASK.search(question)
    if not match:
        return question
    owner = match.group(1).casefold()
    # "Dev's wife Anika's passport" already says who.
    others = _people_on_file(documents) - {owner}
    if any(token in others for token in person_tokens(question)):
        return question
    # "What is Dev's wife's name?" is asking for the name itself.
    if re.search(r"\bname\b|^\s*who\b", question, re.IGNORECASE):
        return question

    def first(name: str) -> str:
        parts = name.split()
        return parts[0].casefold() if parts else ""

    found = set()
    for path, text in documents.items():
        holder = (_document_holder(path, text) or "").casefold()
        field = _SPOUSE_FIELD.search(text)
        if field and holder:
            spouse = first(field.group(1))
            if holder == owner:
                found.add(spouse)
            elif spouse == owner:
                found.add(holder)
        if re.search(r"\bmarriage\b", text, re.IGNORECASE):
            for a, b in _COUPLE.findall(text):
                if owner in (first(a), first(b)):
                    found.add(first(b) if first(a) == owner else first(a))
    # A spouse field can hold a surname first, so the name has to be a known person.
    found &= others
    if len(found) != 1:
        return question
    name = found.pop().capitalize()
    return question[: match.start()] + name + ("'s" if match.group(2) else "") + question[match.end():]


_SPOUSE_FIELD = re.compile(
    r"^[^\S\n]*(?:Name of )?Spouse(?:'s name)?[^\S\n]*(?::|\n|[^\S\n]{2,}|\t)\s*([A-Za-z][A-Za-z .'-]+)",
    re.IGNORECASE | re.MULTILINE,
)
_COUPLE = re.compile(r"^([A-Z][A-Za-z .'-]+?) and ([A-Z][A-Za-z .'-]+?)[^\S\n]*$", re.MULTILINE)
_SPOUSE_ASK = re.compile(
    r"\b([A-Za-z]{3,}?)(?:['\u2019]s|s)\s+(?:wife|husband|spouse)(['\u2019]?s)?\b", re.IGNORECASE
)


def name_the_spouse(question: str, documents: dict[str, str]) -> str:
    """Turn "Dev's wife's passport" into "Anika's passport" when a document says so.

    Only a printed spouse field or a marriage certificate counts, and only when
    every one of them agrees. Otherwise the question is left as it was.
    """
    match = _SPOUSE_ASK.search(question)
    if not match:
        return question
    owner = match.group(1).casefold()
    # "Dev's wife Anika's passport" already says who.
    others = _people_on_file(documents) - {owner}
    if any(token in others for token in person_tokens(question)):
        return question
    # "What is Dev's wife's name?" is asking for the name itself.
    if re.search(r"\bname\b|^\s*who\b", question, re.IGNORECASE):
        return question

    def first(name: str) -> str:
        parts = name.split()
        return parts[0].casefold() if parts else ""

    found = set()
    for path, text in documents.items():
        holder = (_document_holder(path, text) or "").casefold()
        field = _SPOUSE_FIELD.search(text)
        if field and holder:
            spouse = first(field.group(1))
            if holder == owner:
                found.add(spouse)
            elif spouse == owner:
                found.add(holder)
        if re.search(r"\bmarriage\b", text, re.IGNORECASE):
            for a, b in _COUPLE.findall(text):
                if owner in (first(a), first(b)):
                    found.add(first(b) if first(a) == owner else first(a))
    # A spouse field can hold a surname first, so the name has to be a known person.
    found &= others
    if len(found) != 1:
        return question
    name = found.pop().capitalize()
    return question[: match.start()] + name + ("'s" if match.group(2) else "") + question[match.end():]


def answer_names_other_holder(
    answer: str, citations: list[str], chunks: list[dict]
) -> bool:
    """True when the answer names a person who is not who the cited file is about.

    The model wrote \"Arjun Dominic's passport number is X1234567\" while citing
    Dominic_Passport.pdf — the number is right, the name is dangerously wrong.
    """
    if not citations or not answer:
        return False
    cited = [
        chunk
        for chunk in chunks
        if chunk.get("source_path") and Path(chunk["source_path"]).name in citations
    ]
    if not cited:
        return False
    holders = set()
    for chunk in cited:
        path, text = chunk["source_path"], chunk.get("content", "")
        printed = _labeled_field(text, r"Full name") or _labeled_field(text, r"Given names?")
        # Credit_Card_Statement is not a person called Credit. A file name only
        # says who the holder is when it names an ID document.
        stem = Path(path).stem.replace("_", " ")
        if printed or _ID_DOCUMENT.search(stem):
            name = _document_holder(path, text)
            if name:
                holders.add(name.casefold())
    if not holders:
        return False
    # First name only. "Arjun Dominic" is not the holder "Dominic", and
    # "Dominic Kumar Menon" is.
    return any(
        not any(first.startswith(holder) or holder.startswith(first) for holder in holders)
        for first in _possessive_first_names(answer)
    )


def confirmed_name_question(
    question: str, clarify_reply: str, prior_question: str
) -> str | None:
    """If the user confirmed a \"Did you mean …?\" turn, return the rewritten ask.

    \"yes\" / \"Maya\" retry the prior question with that name. Anything else
    (\"what\", \"fix it\") is a new question — do not keep May in play.
    """
    if not clarify_reply.startswith(CLARIFY_PREFIX):
        return None
    suggestion = clarify_reply.removeprefix(CLARIFY_PREFIX).strip().rstrip("?")
    suggestion = suggestion.split(" or ")[0].strip()
    if not suggestion:
        return None
    text = question.strip()
    if _CONFIRM.fullmatch(text):
        return rewrite_with_suggestion(text, suggestion, prior_question)
    # Short name-only replies: "Maya" or "Maya Rivera".
    words = text.split()
    if len(words) <= 3 and re.fullmatch(r"[A-Za-z][A-Za-z' -]+", text):
        chosen = words[0]
        fold = chosen.casefold()
        if fold in _NOT_A_NAME:
            return None
        sug = suggestion.casefold()
        if fold == sug or fold.startswith(sug) or sug.startswith(fold):
            return rewrite_with_suggestion(text, suggestion, prior_question)
        if chosen[0].isupper() and len(fold) >= 3:
            return rewrite_with_suggestion(text, chosen, prior_question)
    return None