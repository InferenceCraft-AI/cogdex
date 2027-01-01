"""Say in full what a short follow-up asks, and forget the chat when a question needs none of it.

"What was the ending balance on my Bank of America statement?" was answered from
another bank's statement when it came after five other questions, and right when asked
first. Earlier turns pull in other documents, so they are kept only for a question that
leans on them. "And Ava's?" leans on them, and is spelled out here, in code.
"""

from __future__ import annotations

import re

from cogdex import grounded

_LEANS = re.compile(
    r"\b(?:it|its|he|she|him|his|hers?|they|them|their|theirs|that|this|those|these|there|one|ones|same|"
    r"again|also|too|instead|else|other|others|another|previous(?!\s+(?:amount|balance|bill|payment|charges?|statement|employer|address))|earlier|above|both|then)\b"
    r"|^\W*(?:and|or|but|so|what about|how about|ok|okay|yes|no)\b",
    re.IGNORECASE,
)
_ASKS = re.compile(
    r"^\W*(?:what|whats|what's|when|whens|where|who|whos|whose|which|how|is|are|was|were|does|do|did|has|have|can)\b",
    re.IGNORECASE,
)
# With a name and only these, what is being asked about came before: "When does Ava's expire?"
_SAYS_LITTLE = frozenset(
    ["about", "address", "amount", "any", "are", "balance", "bill", "can", "card", "date", "did", "do", "document",
     "documents", "does", "due", "end", "expire", "expired", "expires", "expiry", "find", "for", "from", "get", "give",
     "has", "have", "how", "is", "issued", "last", "long", "many", "me", "much", "my", "name", "need", "new", "number",
     "of", "on", "our", "own", "owe", "paid", "pay", "please", "renew", "say", "start", "status", "tell", "the", "to",
     "total", "type", "valid", "was", "were", "what", "whats", "when", "where", "which", "who", "whose", "will", "year"]
)
# Words for a kind of paper, which may narrow down what was asked before: "dental number".
_KINDS = frozenset(
    ["health", "dental", "vision", "car", "auto", "home", "life", "renters", "insurance", "policy", "member", "group",
     "bank", "savings", "checking", "credit", "loan", "mortgage", "rent", "lease", "tax", "water", "gas", "electric",
     "phone", "mobile", "internet", "medical", "pet", "school", "account", "statement", "receipt", "certificate"]
)
_ANOTHER = re.compile(
    r"^\W*(?:and\s+|or\s+|ok(?:ay)?,?\s+)*(?:what about\s+|how about\s+|what(?:\s+is|\s+was|['\u2019]?s)\s+|for\s+|also\s+)?(?P<name>[^\W\d_]{2,})(?:['\u2019]?s)?\W*$",
    re.IGNORECASE,
)
_THE_NUMBER = re.compile(
    r"^\W*(?:and\s+|ok(?:ay)?,?\s+)*(?:(?:please\s+)?(?:give|tell|show)(?:\s+me)?|what(?:['\u2019]?s| is)|need)?\s*the\s+number\W*(?:please\W*)?$",
    re.IGNORECASE,
)
_NUMBERED = re.compile(r"\b(?:passport|visa|driver'?s? licen[cs]e|licen[cs]e)\b", re.IGNORECASE)
# "the Verizon bill" in "How much is the Verizon bill?"
_THING = re.compile(
    r"\b(?P<thing>(?:the|my|our|[^\W\d_]+['\u2019]s)\s+[^?.!,]+?)"
    r"(?:\s+(?:expires?|expired|due|ends?|issued|valid|start|cost))?\s*\W*$",
    re.IGNORECASE,
)


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", re.sub(r"['\u2019]s?\b", "", text))


def _named(question: str, known: set[str]) -> list[str]:
    return [word for word in _words(question) if word.casefold() in known]


# "What type of visa does Omar have?" is about Omar's visa.
_HAS = re.compile(r"\b(?:type|kind|class|sort)\s+of\s+(?P<thing>\w+)\s+(?:does|do|is)\s+(?P<name>\w+)\b", re.IGNORECASE)
_WHOSE = re.compile(r"\b(?:his|her|their)\b(?=\s+[^\W\d_])", re.IGNORECASE)
_WHO = re.compile(r"\b(?:he|she)\b", re.IGNORECASE)


def _with_the_person(question: str, before: str, known: set[str]) -> str:
    """"Who is his doctor?" after a question about Omar is about Omar's doctor.

    Left as it was, the model gave somebody else's.
    """
    then = {name.casefold() for name in _named(before, known)}
    if len(then) != 1 or _named(question, known) or not grounded.is_lookup(question):
        return question
    if len(_WHOSE.findall(question)) + len(_WHO.findall(question)) != 1:
        return question
    name = next(iter(then)).capitalize()
    return _WHO.sub(name, _WHOSE.sub(f"{name}'s", question))


def _in_full(question: str, before: str | None, known: set[str]) -> str:
    """``question`` with what it leaves out taken from the one before it."""
    if not before:
        return question
    question = _with_the_person(question, before, known)
    other = _ANOTHER.match(question)
    if other:
        bare = other["name"]
        name = next((n for n in (bare, re.sub(r"s$", "", bare)) if n.casefold() in known), None)
        then = _named(before, known)
        if name and len(set(map(str.casefold, then))) == 1:
            return re.sub(rf"\b{re.escape(then[0])}\b", name.capitalize(), before)
        return question
    if _THE_NUMBER.match(question):
        document = _NUMBERED.search(before)
        then = _named(before, known)
        if document and len(set(map(str.casefold, then))) == 1:
            return f"What is {then[0].capitalize()}'s {document[0]} number?"
        return question
    if len(question.split()) <= 6 and len(re.findall(r"\bit\b", question, re.IGNORECASE)) == 1 and _ASKS.match(question):
        has = _HAS.search(before)
        if has and has["name"].casefold() in known:
            return re.sub(r"\bit\b", f"{has['name'].capitalize()}'s {has['thing']}", question, flags=re.IGNORECASE)
        thing = _THING.search(before)
        if thing and len(thing["thing"].split()) <= 7 and not re.search(r"\b(?:and|or|did|does|is|was)\b", thing["thing"], re.IGNORECASE):
            whole = re.sub(r"\s+(?:number|name)$", "", thing["thing"], flags=re.IGNORECASE)
            return re.sub(r"\bit\b", lambda _: whole, question, flags=re.IGNORECASE)
    return question


_KEYWORDS_ASK = re.compile(
    r"\b(?:id|number|no|account|balance|bill|amount|premium|deductible|phone|address|due|expiry|total)\b", re.IGNORECASE
)


def names_a_paper(question: str, titles: list[str]) -> bool:
    """"aetna id" or "electric bill fernway": bare words, one of them the name of one paper."""
    words = [word.casefold() for word in _words(question)]
    if not 2 <= len(words) <= 5 or _LEANS.search(question) or _ASKS.match(question):
        return False
    # Whose passport is meant may well be in the chat.
    if _NUMBERED.search(question) or not _KEYWORDS_ASK.search(question):
        return False
    pages = [{word.casefold() for word in _words(title.replace("_", " "))} for title in titles]
    return any(
        len(word) > 2 and word not in _SAYS_LITTLE | _KINDS and 1 <= sum(word in page for page in pages) <= 2
        for word in words
    )


def stands_alone(question: str, known: set[str]) -> bool:
    """Whether a question says for itself who or what it is about."""
    if not grounded.is_lookup(question) or not _ASKS.match(question) or _LEANS.search(question):
        return False
    words = _words(question)
    telling = [word for word in words if word.casefold() not in _SAYS_LITTLE | known]
    # A name in the middle of a sentence: "Verizon", "Bank of America".
    proper = any(word[0].isupper() and word != "I" for word in words[1:] if word.casefold() not in known)
    about = bool(_named(question, known)) or proper or bool(re.search(r"\b(?:my|our)\b", question, re.IGNORECASE))
    return about and bool(telling)


def spelled_out(question: str, history: list[dict[str, str]], known: set[str]) -> str:
    """``question`` in full, following a chain such as "And Ava's?", "And Sam's?"."""
    before: str | None = None
    for turn in history:
        if turn.get("role") == "user":
            before = _in_full(turn["content"], before, known)
    return _in_full(question, before, known)
