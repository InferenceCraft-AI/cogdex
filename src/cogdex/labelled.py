"""Read a value from beside its label, on any kind of document, without the model.

"Policy number  HA-5521-0098" answers "What is our car insurance policy number?".
The model copies such a value correctly most of the time, which is not enough for a
number somebody will write on a form.

It is strict, because a wrong value looks as sure as a right one. Every word of the
question has to be the label, the kind of document, or the person it belongs to, and
only one value may fit. Anything else is left to the model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from cogdex.dates import date_order, dates_in, order_unclear
from cogdex.expiry import _first_date
from cogdex.extract import extract
from cogdex.travel import is_travel_history

# One spelling for the ways a page and a person say the same thing.
_SAME = [
    (r"\bdriv(?:er|ing)'?s?\s+licen[cs]es?\b|\bdln?\b|\blicen[cs]e\b(?!\s+plate)", " licence "),
    (r"\blicen[cs]e\s+plate\b|\bplate\s+number\b", " plate "),
    (r"\bdate\s+of\s+birth\b|\bbirth\s*da(?:te|y)\b|\bdob\b|\bborn\b", " birth "),
    (r"\bdate\s+of\s+expir\w+\b|\bexpir\w+(?:\s+date)?\b|\bexp\b|\bvalid\s+until\b|\bends?\b", " expiry "),
    (r"\bdate\s+of\s+issue\b|\bissued?(?:\s+date)?\b|\biss\b", " issue "),
    (r"\bsocial\s+security(?:\s+(?:number|no))?\b|\bssn\b", " ssn "),
    (r"\bemployer\s+(?:identification|id)(?:\s+(?:number|no))?\b|\bein\b", " ein "),
    (r"\bvehicle\s+identification(?:\s+(?:number|no))?\b|\bvin(?:\s+(?:number|no))?\b", " vin "),
    (r"\b(?:e-?mail)(?:\s+address)?\b", " email "),
    (r"\b(?:phone|telephone|tel)(?:\s+(?:number|no))?\b", " phone "),
    (r"\bi-?\s?797[a-c]?\b", " i797 "),
    (r"\bh-?\s?1b\b", " h1b "),
    (r"\bw-?\s?2\b", " w2 "),
    # Glasses prescriptions print the Latin: oculus dexter, oculus sinister.
    (r"\bright\s+eye\b|\bod\b", " od "),
    (r"\bleft\s+eye\b|\bos\b", " os "),
    (r"\bdba\b|\bdoing\s+business\s+as\b|\b(?:business|trade)\s+name\b", " dba "),
    (r"\bpcp\b|\bprimary\s+care\s+(?:physician|doctor|provider)\b|\bfamily\s+doctor\b", " doctor "),
    (r"\bhgt\b", " height "),
    (r"\badjusted\s+gross\s+income\b", " agi "),
    # What an investment account is worth is its balance.
    (r"\b(?:total|account|portfolio)\s+value\b", " balance "),
    (r"\bautomobile\b|\bauto\b", " car "),
    (r"\bhomeowners?\b", " home "),
    (r"\brenter'?s\b", " renters "),
    (r"\b(?:id|identification)\s+(?:number|no)\b|\b(?:id|no|num|nbr)\b|#", " number "),
]
_SAME_COMPILED = [(re.compile(pattern, re.IGNORECASE), word) for pattern, word in _SAME]

_ASKING = frozenset(
    ["what", "whats", "which", "when", "whens", "who", "whos", "how", "much", "is", "are", "was", "were", "be", "do", "does", "did", "the", "a", "an", "of", "on", "in", "for", "at", "to", "from", "my", "our", "your", "me", "i", "we", "us", "it", "its", "this", "that", "please", "pls", "tell", "give", "show", "find", "get", "know", "can", "could", "would", "you", "have", "has", "had", "need", "want", "say", "says", "printed", "listed", "s", "and", "date"]
)
# Alone, these say too little about what is being asked.
_VAGUE = frozenset({"number", "name", "type", "code", "status", "total", "amount", "address", "phone", "plan", "card"})
# These need more than one value, a sum, or judgement.
_NOT_ONE_VALUE = re.compile(
    r"\b(?:all|every|each|both|list|or|not|why|where|summar\w+|explain|compare|difference|between|"
    r"how\s+(?:many|long|old|do|does|can|to)|last|latest|next|first|second|third|old|new|previous|"
    r"still|if|after|before|during|since|more|less|most|least|largest|total)\b|\band\s+(?:when|what|who|how)\b",
    re.IGNORECASE,
)
# "Has it expired?" wants a yes or no.
_YES_NO = re.compile(r"^\W*(?:has|have|is|are|was|were|does|do|did|will|can|could|should)\b(?!\s+you\b)", re.IGNORECASE)
_RELATION = re.compile(
    r"\b(?:wife|husband|spouse|partner|son|daughter|child|kid|mother|father|mom|mum|dad|parent|"
    r"brother|sister|baby|family)(?:['\u2019]?s)?\b",
    re.IGNORECASE,
)

_PIECE = re.compile(
    r"^(?:\d{1,2}[a-z]?[.)]\s+)?(?P<label>[^\W\d_][^:|]{0,58}?)\s*(?::\s*|\s*\|\s*|\t+|\s{2,})(?P<value>\S.*)$"
)
_HOLDER_LABEL = re.compile(
    r"(?:full |legal |account |member |subscriber |employee |patient |student )?name|names? of holder|patient|"
    r"student|employee|member|subscriber|cardholder|named insureds?|insured|customer|account holders?|"
    r"taxpayers?|tenants?|borrowers?|beneficiary|owner|policy ?holder|sold to|bill(?:ed)? to",
    re.IGNORECASE,
)
_PLURAL = re.compile(r"(?:[^su]s|\bdependents)$", re.IGNORECASE)


_EXPIRING = {
    "passport": "passport", "licence": "driver's licence", "visa": "visa", "approval": "approval notice",
}


@dataclass(frozen=True)
class Reading:
    path: str
    title: frozenset[str]
    # First names of the people it belongs to, and the name as it would be written.
    holders: frozenset[str]
    owner: str | None
    kind: str | None
    # Whether the page itself names them, not only its filename.
    named: bool
    # (words of the label, the label to say, value, whether checked while extracting)
    values: tuple[tuple[frozenset[str], str, str, bool], ...]
    # "Sam Rivera's" says no more than "Sam's".
    surnames: frozenset[str] = frozenset()


def _words(text: str) -> frozenset[str]:
    text = text.replace("\u2019", "'").replace("_", " ")
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    for pattern, word in _SAME_COMPILED:
        text = pattern.sub(word, text)
    found = re.findall(r"[^\W_]+", re.sub(r"'s\b", " ", text.casefold()))
    return frozenset(
        word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word
        for word in found
    ) - {"date", "of", "the"}


def _pairs(text: str) -> list[tuple[str, str]]:
    """Every label with the value on its line, or alone on the line under it."""
    found: list[tuple[str, str]] = []
    lines = [line.strip() for line in text.splitlines()]
    for at, line in enumerate(lines):
        if not line or len(line) > 160:
            continue
        columns = [part for part in re.split(r"\s{2,}|\t+", line.strip("| ")) if part]
        # "Name: Nia Cole | DOB: 10/28/2021 | PCP: Dr. Lund"
        barred = [part.strip() for part in line.split(" | ")]
        if len(barred) > 1 and all(re.match(r"[^:]{2,58}:\s*\S", part) for part in barred):
            columns = barred
        labelled = [part for part in columns if re.match(r"[^:]{2,58}:\s*\S", part)]
        if len(labelled) > 1 and len(labelled) == len(columns):
            pieces = columns
        elif len(columns) > 2 or line.count("|") > 3:
            # A table row. Which column was meant is not for a pattern to say.
            continue
        else:
            pieces = [line.strip("| ")]
        for piece in pieces:
            match = _PIECE.match(piece)
            if match:
                found.append((match["label"].strip(), match["value"].strip(" |")))
        if re.fullmatch(r"[^\W\d_][^:]{1,40}:", line) and at + 1 < len(lines):
            under = lines[at + 1]
            if under and ":" not in under and len(under) <= 60:
                found.append((line[:-1].strip(), under))
    return found


def _people(value: str) -> list[str]:
    """First names in "Sam Rivera and Maya Rivera" or "RIVERA, SAM"."""
    names = []
    for person in re.split(r"\s+(?:and|&)\s+", value, flags=re.IGNORECASE):
        if person.count(",") == 1:
            person = person.split(",")[1]
        words = re.findall(r"[^\W\d_]{2,}", person)
        if words:
            names.append(words[0].casefold())
    return names


@lru_cache(maxsize=2048)
def read(path: str, text: str) -> Reading | None:
    """What one document says beside its labels."""
    stem = Path(path).stem
    if stem.upper().endswith("INDEX") or is_travel_history(text):
        return None
    lines = [line for line in text.splitlines() if line.strip()]
    # Under a few lines of its own details, the letterhead is still the first heading.
    past = next((at for at, line in enumerate(lines[:5]) if not _pairs(line)), 0)
    head = lines[: max(3, past + 1)]
    # Its headings, not a field that happens to be on the first lines.
    headings = [
        line for line in head if len(line) < 80 and not _pairs(line) and not line.rstrip().endswith(":")
    ]
    # A stray "#" in a border stamp must not make "number" part of the name.
    title = (_words(stem) | _words(" ".join(headings))) - {"number", "name", "type", "code"}

    values: list[tuple[frozenset[str], str, str, bool]] = []
    holders: list[str] = []
    owner = kind = None
    found = extract(path, text)
    if found:
        kind = found.kind
        title |= _words(found.kind_label)
        if found.subject and " " in found.subject:
            holders += _people(found.subject)
            owner = found.subject
        for field in found.fields:
            label = field.predicate
            words = _words(label)
            if kind == "licence" and label == "licence number":
                spelled = "license" if re.search(r"\blicense\b", text, re.IGNORECASE) else "licence"
                label = f"driver's {spelled} number"
                words = frozenset({"licence", "number"})
            values.append((words, label, field.object, True))
    checked = {words for words, *_ in values}
    named = False
    surnames: set[str] = set()
    for label, value in _pairs(text):
        if (_HOLDER_LABEL.fullmatch(label) or label.casefold() == "child") and not re.search(r"\d", value):
            surnames |= set(re.findall(r"[^\W\d_]{2,}", value.casefold())[1:])
        if not holders and not named and _HOLDER_LABEL.fullmatch(label) and not re.search(r"\d", value):
            holders += _people(value)
            named = True
        for part in re.split(r"\s+/\s+", label):
            words = _words(part)
            if words and len(words) <= 6 and words not in checked:
                values.append((words, part, value, False))
    by_page = bool(holders)
    if not holders:
        first = re.findall(r"[A-Z]?[a-z]+|[A-Z]+", stem)
        holders = [word.casefold() for word in first]
    return Reading(path, title, frozenset(holders), owner, kind, by_page, tuple(values), frozenset(surnames))


_MONEY = re.compile(
    r"-?(?:[$€£₹]|[A-Z]{3}\s)?\s?-?\d{1,3}(?:[.,]?\d{3})*(?:[.,]\d{2})?\s?(?:€|[A-Z]{3}|euros?|dollars?)?",
    re.IGNORECASE,
)


def _fits(question: str, value: str) -> bool:
    if len(value) > 90:
        return False
    if re.search(r"\bhow\s+much\b", question, re.IGNORECASE):
        return bool(_MONEY.fullmatch(value))
    if re.search(r"\bwhen\b", question, re.IGNORECASE):
        return bool(dates_in(value) or re.search(r"\b\d{1,2}[:.]\d{2}\b|\b\d{1,2}\s?[ap]\.?m\b", value, re.IGNORECASE))
    if re.search(r"\bwho\b", question, re.IGNORECASE):
        return not re.search(r"\d", value)
    return True


def _say(label: str) -> str:
    """The label as it reads inside a sentence: "VIN" stays, "Policy Number" does not."""
    if label.casefold() == "due":
        return "due date"
    if label == "DBA":
        return "business name (DBA)"
    if label in ("PCP", "Hgt"):
        return {"PCP": "doctor (PCP)", "Hgt": "height"}[label]
    if label in ("OD", "OS"):
        return f"{'right' if label == 'OD' else 'left'} eye ({label})"
    return " ".join(
        word if (word.isupper() and len(word) <= 4) or re.search(r"\d", word) else word.lower()
        for word in label.split()
    )


def _confirmed(page: Reading, label: str, saved: dict[tuple[str, str], str]) -> str | None:
    """The value the user saved from this document for ``label``, if they did."""
    detail = "licence number" if page.kind == "licence" and label.endswith("number") else label.casefold()
    for (path, predicate), value in saved.items():
        # Saved as "car insurance policy number", printed as "policy number".
        if path == page.path and (predicate == detail or predicate.endswith(f" {detail}")):
            return value
    return None


def _beside_name(
    names: set[str], wanted: frozenset[str], documents: dict[str, str]
) -> tuple[str, list[str]] | None:
    """"Sam Rivera: A negative" on a page headed "Family blood types".

    There the label is the person and the heading is what was asked. The model took the
    value from another person's card.
    """
    topic = wanted - {"number", "name", "type", "code"}
    if len(names) != 1 or not topic:
        return None
    name = next(iter(names))
    found: dict[str, tuple[str, str, list[str]]] = {}
    for path, text in documents.items():
        page = read(path, text)
        if page is None or not topic <= page.title:
            continue
        rows = _pairs(text)
        # One name with a value could be a signature. A list has several.
        people = [label for label, value in rows if re.fullmatch(r"(?:[A-Z][\w'\u2019.-]*\s?){2,4}", label)]
        if len(people) < 2:
            continue
        for label, value in rows:
            if label in people and label.split()[0].casefold() == name and len(value) <= 40:
                found.setdefault(value.casefold(), (label, value, []))[2].append(path)
    if len(found) != 1:
        return None
    holder, value, paths = next(iter(found.values()))
    return f"{holder}: **{value}**.", paths


def answer(
    question: str,
    documents: dict[str, str],
    known: set[str],
    saved: dict[tuple[str, str], str] | None = None,
) -> tuple[str, list[str]] | None:
    """The reply and the file it is in, or None to leave the question to the model.

    ``known`` holds first names. ``saved`` maps (path, detail) to a value the user
    confirmed, which counts for more than the page: they may have corrected it.
    """
    if _NOT_ONE_VALUE.search(question) or _RELATION.search(question) or _YES_NO.match(question):
        return None
    # A filename's first word may be "Renters". A person is named on some page.
    known = known & {name for path, text in documents.items() if (page := read(path, text)) and page.named for name in page.holders}
    # Names first: "Tomas" is not the plural of "Toma", and "whats Kevins" is Kevin.
    names: set[str] = set()
    rest = []
    for word in re.findall(r"[^\W_]+(?:['\u2019-][^\W_]+)*", question):
        plain = re.sub(r"['\u2019]s?$", "", word).casefold()
        name = next((form for form in (plain, plain.removesuffix("s")) if form in known), None)
        if name:
            names.add(name)
        else:
            rest.append(word)
    # "What hotel did we stay at" is not about the line "Stay: 12-19 Jun".
    asked = re.sub(r"\b(did\s+(?:\w+\s+){1,3})(?:stay|take)\b|\bdoes(\s+(?:\w+\s+){0,2})take\b", r"\1\2", " ".join(rest), flags=re.IGNORECASE)
    wanted = _words(asked) - _ASKING
    if wanted == {"licence"}:
        # "What's Maya's DL?" is asking for its number.
        wanted = frozenset({"licence", "number"})
    if not wanted or len(names) > 1:
        return None

    listed = _beside_name(names, wanted, documents)
    if listed:
        return listed

    best = 0
    hits: list[tuple[Reading, str, str]] = []
    for path, text in documents.items():
        page = read(path, text)
        if page is None or (names and not names <= page.holders):
            continue
        for words, label, value, _ in page.values:
            left = wanted - words - (page.surnames if names else frozenset())
            # "Policy: HR-33019" is the policy number.
            if "number" in left and re.fullmatch(r"(?=(?:\S*\d){3})[A-Z\d][A-Z\d-]*", value):
                left -= {"number"}
                label = f"{label} number"
            # A Social Security card's one number.
            on_card = (
                wanted == {"ssn"}
                and words == {"number"}
                and re.fullmatch(r"[\d*Xx\u2022]{3}-?[\d*Xx\u2022]{2}-?\d{4}", value)
            )
            if not (words <= wanted or on_card) or not left <= page.title:
                continue
            # "Number  4" beside "Leo's visa number": the label has to say which.
            if words <= _VAGUE and not (wanted - words):
                continue
            if words <= {"number", "name", "type", "code"} and not on_card:
                continue
            # "Bill date" on the gas bill: "bill" only says which document was meant.
            if words <= page.title:
                continue
            if "number" in words and not re.search(r"\d", value):
                continue
            if not _fits(question, value):
                continue
            if len(words) > best:
                best, hits = len(words), []
            if len(words) == best:
                hits.append((page, label, value))
    if not hits:
        return None

    replies: dict[str, tuple[Reading, str, str]] = {}
    files: list[str] = []
    for page, label, value in hits:
        value = _confirmed(page, label, saved or {}) or value
        when = None
        page_text = documents[page.path]
        # 11/06/2026 on a page that never settles day or month first stays as printed.
        unsettled = order_unclear(value) and order_unclear(page_text)
        if not unsettled and re.fullmatch(r"[\d/.\- ]{6,12}|[\w ,.]{6,20}\d{4}|\d{1,2} \w{3,9} \d{4}", value) and (
            re.search(r"\bdate|birth|expir|issue|\bdue\b|dob|\bends?\b", label, re.IGNORECASE)
        ):
            when = _first_date(value, date_order(page_text))
        shown = f"{when:%-d %B %Y}" if when else value
        replies.setdefault(re.sub(r"[\W_]+", "", shown).casefold(), (page, label, shown))
        files.append(page.path)
    if len(replies) != 1:
        return None
    page, label, value = next(iter(replies.values()))
    said = _say(label)
    whose = page.owner or (next(iter(names)).capitalize() if names and page.named else None)
    lead = f"{whose}'s" if names and whose else "The"
    document = _EXPIRING.get(page.kind or "")
    if document and label == "date of expiry":
        if document == "driver's licence" and re.search(r"\blicense\b", documents[page.path], re.IGNORECASE):
            document = "driver's license"
        return f"{lead} {document} expires on **{value}**.", list(dict.fromkeys(files))
    if document and label in ("start date", "date of issue"):
        said = f"{document} {said}"
    lead = f"{lead} {said}"
    verb = "are" if _PLURAL.search(said) else "is"
    return f"{lead} {verb} **{value.rstrip('.')}**.", list(dict.fromkeys(files))
