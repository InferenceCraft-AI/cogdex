"""Tell insurance documents apart by kind, so "my insurance number" is never guessed.

A small local model handed a health card, a passport, and a visa will happily read
a passport number off the wrong block. Which card the user means is decided here,
in code, before the model sees any context.
"""

import re
from pathlib import Path

from cogdex.expiry import _display_name

# Order is the order kinds are listed in when asking the user to choose.
KIND_LABELS = {
    "health": "health",
    "dental": "dental",
    "vision": "vision",
    "car": "car",
    "home": "home",
    "life": "life",
}

_QUESTION_WORDS = {
    "health": r"health|medical|doctor|hospital|aetna|cigna|bcbs|blue cross|blue shield|"
    r"united ?healthcare|humana|kaiser|anthem",
    "dental": r"dental|dentist|teeth",
    "vision": r"vision|eye|eyes|glasses|optical",
    "car": r"car|cars|auto|automobile|vehicle|motor|truck|motorcycle|geico|progressive|"
    r"state farm|allstate",
    "home": r"home|house|homeowners?|renters?|apartment|property",
    "life": r"life",
}

# Line of business decides the kind. A carrier name does not: Progressive sells
# renters policies as well as car policies, and "medical payments" is a coverage
# on both. Brands are only a fallback when the page never says what it covers.
_DOCUMENT_MARKERS = {
    "health": r"health|medical|ppo|hmo|epo|pos(?: ii)?|rx\w*|member id|payer",
    "dental": r"dental|delta dental",
    "vision": r"vision|vsp|eyemed",
    "car": r"auto|automobile|vehicle|vin|collision|bodily injury",
    "home": r"homeowners?|renters?|dwelling|hazard|ho-?[34]\b",
    "life": r"term life|whole life|life policy|death benefit|beneficiary",
}
_BRAND_MARKERS = {
    "health": r"aetna|cigna|blue cross|blue shield|bcbs|united ?healthcare|humana|kaiser|anthem",
    "dental": r"delta dental",
    "vision": r"vsp|eyemed",
    "car": r"geico|progressive|state farm|allstate|liberty mutual",
    "home": r"",
    "life": r"",
}

# Without one of these a document merely mentioning "medical" or "vehicle" is not a card.
_INSURANCE_SIGNAL = re.compile(
    r"\b(?:insurance|insurer|member id|subscriber|policy (?:number|no)|grp)\b"
    # "Policy: HR-33019" above "Insured: Leo Rivera".
    r"|^\s*policy\s*[:#]\s*(?=\S*\d)|^\s*(?:named )?insured\s*:",
    re.IGNORECASE | re.MULTILINE,
)

# Gyms, libraries and airlines print a member ID too. Alone it proves nothing.
_MEMBER_ID = re.compile(r"\bmember id\b", re.IGNORECASE)
_HEALTH_CLUB = re.compile(
    r"\bhealth\s*(?:clubs?|(?:&|and)\s*(?:fitness|racquet|wellness))\b", re.IGNORECASE
)
_GROUP_NUMBER = re.compile(r"\bgroup\s*(?:number|no\b|#|id\b)", re.IGNORECASE)
_MEMBERSHIP = re.compile(
    r"\b(?:gym|fitness|library|club|airlines?|frequent flyer|loyalty|rewards)\b", re.IGNORECASE
)
_CARD_KINDS = ("health", "dental", "vision")

_ASKS_ABOUT_INSURANCE = re.compile(r"\binsur(?:ance|er|ed)\b", re.IGNORECASE)

# FTS5 prefilter for candidate documents; classification then decides for real.
FTS_CANDIDATES = '"insurance" OR "insurer" OR "member" OR "subscriber" OR "policy" OR "grp"'

CLARIFY_PREFIX = "Which insurance do you mean"


def _compile(patterns: dict[str, str]) -> dict[str, re.Pattern[str]]:
    return {kind: re.compile(rf"\b(?:{p})\b", re.IGNORECASE) for kind, p in patterns.items()}


_QUESTION = _compile(_QUESTION_WORDS)
_DOCUMENT = _compile(_DOCUMENT_MARKERS)
_BRAND = _compile({kind: pattern for kind, pattern in _BRAND_MARKERS.items() if pattern})


def asks_about_insurance(text: str) -> bool:
    return bool(_ASKS_ABOUT_INSURANCE.search(text))


def requested_kinds(text: str) -> set[str]:
    """Kinds the user named. Empty means they said only "insurance"."""
    return {kind for kind, pattern in _QUESTION.items() if pattern.search(text)}


_REPLY_FILLER = frozenset({
    "a", "an", "the", "my", "mine", "our", "ours", "your", "his", "her", "hers", "their", "theirs",
    "me", "us", "i", "im", "i'm", "i'd", "id", "i'll", "it", "its", "it's", "is", "was", "be",
    "that", "that's", "thats", "this", "one", "ones", "card", "cards", "plan", "plans", "policy",
    "policies", "insurance", "insurances", "kind", "type", "please", "pls", "yes", "yeah", "yep",
    "ok", "okay", "no", "not", "sorry", "oh", "actually", "mean", "meant", "want", "wanted", "need",
    "for", "of", "in", "on", "about", "and", "or", "both", "all", "any", "every", "each", "either",
    "other", "them", "these", "those", "what", "what's", "whats", "how", "just", "only", "number",
    "numbers", "no.", "don't", "dont", "know", "sure", "guess", "think", "would", "like", "give",
    "show", "tell",
})
_OWN_TOPIC = re.compile(r"passports?|visas?|i-?94|i-?797|licen[cs]es?|tax(?:es)?|ssn|birthdays?", re.IGNORECASE)
_WHO = re.compile(r"\bfor\s+[a-z]+\b|\b[a-z]+['\u2019]s\b", re.IGNORECASE)


def answers_clarify(reply: str, asked: str = "") -> bool:
    """Whether a reply to "Which insurance do you mean…?" picks one.

    "Health", "the car one" and "Leo's dental card" do. "What's Leo's favorite
    color?" and "my home address" are questions of their own, and folding them
    into the insurance question asked about insurance all over again.
    """
    words = re.findall(r"[\w'.-]+", reply.replace("\u2019", "'"))
    if len(words) == 1:
        return not _OWN_TOPIC.fullmatch(words[0].strip("."))
    rest = reply.replace("\u2019", "'")
    for pattern in _QUESTION.values():
        rest = pattern.sub(" ", rest)
    rest = _WHO.sub(" ", rest).casefold()
    known = _REPLY_FILLER | set(re.findall(r"[\w'-]+", asked.casefold().replace("\u2019", "'")))
    return all(word.strip(".-'") in known for word in re.findall(r"[\w'.-]+", rest) if word.strip(".-'"))


_INSURANCE_NUMBER = re.compile(
    r"\binsurance(?:\s+card)?\s+(?:number\b|no\b\.?|num\b|id\b(?:\s+(?:number\b|no\b\.?))?|#)", re.IGNORECASE
)


def name_the_number(question: str) -> str:
    """"Renters insurance number" is printed as "Policy Number", and a health card's as "ID".

    Asked in the question's own words, a right answer was thrown away because no
    "renters number" is printed anywhere, and a group number was let through.
    """
    kinds = requested_kinds(question)
    if not kinds:
        return question
    if kinds <= set(_CARD_KINDS):
        return _INSURANCE_NUMBER.sub("insurance member ID", question)
    if kinds.isdisjoint(_CARD_KINDS):
        return _INSURANCE_NUMBER.sub("insurance policy number", question)
    return question


_POLICY_NUMBER = re.compile(r"\bpolicy\s*(?:(?:numbers?|num|no|id)\b\.?|#)", re.IGNORECASE)
_CARD_ID = re.compile(r"\b(?:member|subscriber|enrollee)\s*(?:id|number|no|#)|^\s*id\b", re.IGNORECASE | re.MULTILINE)
MEMBER_ID_INSTEAD = "Your card shows a member ID instead of a policy number."


def member_id_instead(question: str, documents: list[str]) -> str | None:
    """The question asked for a member ID, when no card in scope prints a policy number."""
    if not _POLICY_NUMBER.search(question):
        return None
    if any(classify(text) not in _CARD_KINDS for text in documents):
        return None
    cards = [text for text in documents if _CARD_ID.search(text)]
    if not cards or any(_POLICY_NUMBER.search(text) for text in cards):
        return None
    return _POLICY_NUMBER.sub("member ID", question)


_ASKS_MEMBER_ID = re.compile(r"\bmember\s*ids?\b", re.IGNORECASE)
_READ_ID = re.compile(
    r"^\s*(?:(?:member|subscriber|enrollee)\s*(?:id|number|no\b\.?|#)|id)\s*(?:number|no\b\.?)?[ \t:#]*"
    r"(?P<id>[A-Z0-9-]*\d[A-Z0-9-]*(?: [A-Z0-9-]*\d[A-Z0-9-]*)*)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def member_ids(question: str, documents: dict[str, str]) -> tuple[str, list[str]] | None:
    """Every card's member ID, when several people's cards fit and nobody was named.

    "My" does not say whose card. The model gave up on three health cards, and
    read Maya's dental ID out as "my" own.
    """
    instead = member_id_instead(question, list(documents.values()))
    asked = instead or question
    if not _ASKS_MEMBER_ID.search(asked) or any(p.search(question) for p in _BRAND.values()):
        return None
    if any(classify(text) not in _CARD_KINDS for text in documents.values()):
        return None
    rest = _ASKS_MEMBER_ID.sub(" ", asked)
    for pattern in _QUESTION.values():
        rest = pattern.sub(" ", rest)
    words = re.findall(r"[\w'-]+", rest.casefold().replace("\u2019", "'"))
    # A name, a date or anything else narrows it down: not a plain "what's my ID".
    if not set(words) <= _REPLY_FILLER | {"are", "find", "can", "you", "get"}:
        return None
    cards = {source: text for source, text in documents.items() if _CARD_ID.search(text)}
    read = {source: {m["id"] for m in _READ_ID.finditer(text)} for source, text in cards.items()}
    # One that cannot be read must not go missing from the list without a word.
    if len(cards) < 2 or any(len(ids) != 1 for ids in read.values()):
        return None
    if len(set.union(*read.values())) < 2:
        return None
    lead = (
        "These cards show a member ID instead of a policy number:"
        if instead
        else "More than one card shows a member ID:"
    )
    lines = [f"- {_display_name(source)}: {next(iter(ids))}" for source, ids in read.items()]
    return "\n".join([lead, "", *lines]), list(read)


def _only_a_membership(text: str) -> bool:
    """Whether a member ID is the only thing that makes this look like insurance."""
    rest = _HEALTH_CLUB.sub(" ", _MEMBER_ID.sub(" ", text))
    if _INSURANCE_SIGNAL.search(rest) or _GROUP_NUMBER.search(rest):
        return False
    if any(_BRAND[kind].search(rest) for kind in _CARD_KINDS):
        return False
    title = "\n".join([line for line in rest.splitlines() if line.strip()][:3])
    if _HEALTH_CLUB.search(text) or _MEMBERSHIP.search(title):
        return True
    return not any(_DOCUMENT[kind].search(rest) for kind in _CARD_KINDS)


def classify(text: str) -> str | None:
    """The single insurance kind a document is, or None if it is not an insurance card."""
    if not _INSURANCE_SIGNAL.search(text) or _only_a_membership(text):
        return None
    # A dental card is a PPO with a member ID too, so what its title says decides.
    title = "\n".join([line for line in text.splitlines() if line.strip()][:3])
    if not re.search(r"\b(?:health|medical|rx)\b", title, re.IGNORECASE):
        named = [kind for kind in ("dental", "vision") if _DOCUMENT[kind].search(title)]
        if len(named) == 1:
            return named[0]
    scores = {kind: len(pattern.findall(text)) for kind, pattern in _DOCUMENT.items()}
    if not any(scores.values()):
        scores = {kind: len(_BRAND[kind].findall(text)) if kind in _BRAND else 0 for kind in KIND_LABELS}
    best = max(scores.values())
    if not best:
        return None
    return next(kind for kind in KIND_LABELS if scores[kind] == best)


def is_renters(text: str) -> bool:
    """Whether a home policy covers a tenant's belongings and not the building."""
    if re.search(r"\bho-?4\b", text, re.IGNORECASE):
        return True
    if re.search(r"\bho-?[3568]\b|\bdwelling\b", text, re.IGNORECASE):
        return False
    return bool(re.search(r"\brenters?\b", text, re.IGNORECASE))


_NOT_A_POLICY = re.compile(r"\bFEDERAL TAX RETURN TOTALS\b|\bU\.?S\.? Individual Income Tax Return\b", re.IGNORECASE)
# More than this and the names bury the question.
_NAMED_CHOICES = 5


def is_not_a_policy(text: str) -> bool:
    """A whole tax return. The pieces of one that mention insurance do not say so."""
    return bool(_NOT_A_POLICY.search(text))


def group_by_kind(documents: dict[str, str]) -> dict[str, list[str]]:
    """Map each insurance kind to the source paths of documents of that kind."""
    grouped: dict[str, list[str]] = {}
    for source, text in documents.items():
        # A tax return has a page on health coverage, and an index names every card.
        if is_not_a_policy(text) or re.search(r"(?:^|[^a-z])index$", Path(source).stem, re.IGNORECASE):
            continue
        kind = classify(text)
        if kind:
            grouped.setdefault(kind, []).append(source)
    return {kind: grouped[kind] for kind in KIND_LABELS if kind in grouped}


def only_document_named(question: str, documents: dict[str, str]) -> str | None:
    """The one insurance paper with every telling word of the question on it.

    Travel, pet and flood cover have no kind above. "The flood insurance estimate" was
    met with "health, dental, vision, car, home, or life?".
    """
    words = {
        re.sub(r"'s?$", "", word)
        for word in re.findall(r"[^\W\d_][\w'-]{2,}", question.casefold().replace("\u2019", "'"))
    } - _REPLY_FILLER - {"much", "many", "when", "who", "where", "does", "are", "cost", "expire", "expires"}
    if not words:
        return None
    fits = [
        path
        for path, text in documents.items()
        if (page := f"{re.sub(r'[_-]+', ' ', Path(path).stem)}\n{text}")
        and re.search(r"\binsur|\bpolicy\b", page, re.IGNORECASE)
        and not is_not_a_policy(text)
        and not Path(path).stem.upper().endswith("INDEX")
        and all(re.search(rf"\b{re.escape(word)}\b", page, re.IGNORECASE) for word in words)
    ]
    return fits[0] if len(fits) == 1 else None


def _describe(kind: str, sources: list[str]) -> str:
    names = ", ".join(_display_name(source) for source in sources)
    return f"{KIND_LABELS[kind]} ({names})"


def _join(items: list[str], word: str = "or") -> str:
    if len(items) <= 2:
        return f" {word} ".join(items)
    return ", ".join(items[:-1]) + f", {word} {items[-1]}"


def clarify(found: dict[str, list[str]]) -> str:
    if sum(map(len, found.values())) > _NAMED_CHOICES:
        options = [KIND_LABELS[kind] for kind in found]
    else:
        options = [_describe(kind, sources) for kind, sources in found.items()]
    return f"{CLARIFY_PREFIX}: {_join(options)}?"


def not_found(wanted: set[str], found: dict[str, list[str]]) -> str:
    asked = _join([KIND_LABELS[kind] for kind in KIND_LABELS if kind in wanted])
    missing = f"I couldn't find {asked} insurance in your files."
    if not found:
        return missing
    have = _join([_describe(kind, sources) for kind, sources in found.items()], "and")
    return f"{missing} The insurance I have is {have}."


def only_kind_note(kind: str) -> str:
    return (
        f"This is from your {KIND_LABELS[kind]} insurance, the only insurance I found in "
        "your files. If you meant another kind, like car insurance, add that document first."
    )
