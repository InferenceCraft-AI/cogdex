"""Postal addresses: the one inside an Indian passport, and answers that are not one.

The last page of an Indian passport prints the holder's address, but OCR often loses
the "Address" label above it. The model then gives any number it can see. The address
is found here by its shape instead: it ends in a PIN code, a state and "INDIA".
"""

from __future__ import annotations

import re
from pathlib import Path

from cogdex import iddates

ASKS = re.compile(r"\baddress\b(?!\s+book)|\bwhere do(?:es)?\b.*\blive\b", re.IGNORECASE)
_NOT_POSTAL = re.compile(r"\b(?:e-?mail|web|ip)\b", re.IGNORECASE)
_INDIA = re.compile(r"\bindian?\b", re.IGNORECASE)
_IN_PASSPORT = re.compile(r"\bpassports?\b", re.IGNORECASE)

_LAST_LINE = re.compile(r"^[^\n]*[A-Z]{3,},?[^\S\n]*INDIA[^\S\n]*$", re.MULTILINE)
_PIN = re.compile(r"\b[1-9]\d{5}\b")
_LABEL = re.compile(r"\b(?:address|name|father|mother|spouse|guardian|passport|file|date)\b", re.IGNORECASE)
# The passport number is punched through the page, so it lands between the lines.
_PASSPORT_NUMBER = re.compile(r"[A-Z]\s?\d{7}")
_US_ZIP = re.compile(r"\b[A-Z]{2},?\s+\d{5}(?:-\d{4})?\b")
_FILLER = frozenset(
    ["the", "his", "her", "their", "your", "this", "that", "and", "are", "was", "for", "from", "not", "address", "home", "house", "postal", "mailing", "street", "number", "full", "current", "live", "lives", "living", "document", "documents", "printed", "shown", "listed", "stated", "according", "notice", "form", "approval", "card", "file", "passport", "visa"]
)

NOTE = "This is the address printed in the passport, so it may be an old one."


def asks(question: str) -> bool:
    return bool(ASKS.search(question)) and not _NOT_POSTAL.search(question)


def indian_address(text: str) -> str | None:
    """The address on an Indian passport's last page, or None."""
    lines = text.split("\n")
    found: list[str] = []
    for at, line in enumerate(lines):
        if not _LAST_LINE.fullmatch(line.strip()):
            continue
        block = [line.strip()]
        for above in reversed(lines[max(0, at - 5) : at]):
            above = above.strip()
            if _LABEL.search(above) or len(block) == 5:
                break
            if not above or _PASSPORT_NUMBER.fullmatch(above):
                continue
            # The address is in capitals. Garbled Hindi beside it is not.
            if not above.isupper():
                break
            block.insert(0, above)
        # A name above it, from the line before, is not part of the address.
        while len(block) > 2 and not re.search(r"\d", block[0]) and re.search(r"\d", block[1]):
            block.pop(0)
        if len(block) > 1 and _PIN.search(" ".join(block)):
            found.append(", ".join(part.strip(" ,") for part in block))
    # Passages overlap, so the same address can appear again with its start cut off.
    whole = max(found, key=len, default=None)
    if whole and all(_PIN.findall(other)[-1:] == _PIN.findall(whole)[-1:] for other in found):
        return whole
    return None


def answer(question: str, documents: dict[str, str]) -> tuple[str, list[str], str] | None:
    """The address in the passport of the person asked about: reply, files and a note."""
    if not asks(question) or not (_INDIA.search(question) or _IN_PASSPORT.search(question)):
        return None
    passports = {
        path: text for path, text in documents.items() if iddates._is("passport", path, text)
    }
    found = {
        path: address
        for path, text in iddates._owned(question, passports).items()
        if (address := indian_address(text))
    }
    if len(set(found.values())) != 1:
        return None
    path, address = next(iter(found.items()))
    holder = iddates.people._document_holder(path, documents[path])
    return f"{holder}'s address in India is **{address}**.", [Path(p).name for p in found], NOTE


_US_LAST_LINE = re.compile(r"^(?P<city>[A-Za-z .'-]{2,30}),?\s+(?P<state>[A-Z]{2}),?\s+(?P<zip>\d{5})(?:-\d{4})?\W*$")
_STREET = re.compile(r"^(?:Address\s*:\s*|8\.\s*)?(?P<street>\d{1,6}\s+[A-Za-z0-9][\w .#'/-]{3,50})$", re.IGNORECASE)
_WHOLE_QUESTION = re.compile(
    r"^\W*(?:what(?:['\u2019]?s| is)\s+)?(?P<name>[A-Za-z]{2,})(?:['\u2019]?s)?\s+(?:(?:home|current|full|mailing|street)\s+)?address\W*$"
    r"|^\W*where do(?:es)?\s+(?P<who>[A-Za-z]{2,})\s+live\W*$",
    re.IGNORECASE,
)


def _under_name(name: str, text: str) -> dict[tuple[str, str], str]:
    """US addresses printed under a person's name, as on an envelope or a licence."""
    lines = [line.strip() for line in text.split("\n")]
    found = {}
    for at in range(2, len(lines)):
        last, street = _US_LAST_LINE.match(lines[at]), _STREET.match(lines[at - 1])
        if not last or not street:
            continue
        # A joint account puts the second name between the first and the street.
        above = " ".join(lines[max(0, at - 4) : at - 1])
        if not re.search(rf"\b{re.escape(name)}\b", above, re.IGNORECASE):
            continue
        key = street["street"].split()[0], last["zip"]
        found.setdefault(key, f"{street['street']}, {last['city']}, {last['state']} {last['zip']}")
    return found


def home(question: str, documents: dict[str, str]) -> tuple[str, list[str]] | None:
    """Where a person's own mail goes, when most of it agrees.

    Asked for an address, the model gave the internet company's return address at the
    top of the bill.
    """
    asked = _WHOLE_QUESTION.match(question)
    if not asked:
        return None
    name = asked["name"] or asked["who"]
    if name.casefold() in {"the", "my", "our", "your", "his", "her", "their", "you", "email"}:
        return None
    seen: dict[tuple[str, str], tuple[list[str], list[str]]] = {}
    for path, text in documents.items():
        for key, address in _under_name(name, text).items():
            spelled, paths = seen.setdefault(key, ([], []))
            spelled.append(address)
            paths.append(path)
    ranked = sorted(seen.values(), key=lambda found: len(found[1]), reverse=True)
    if not ranked or len(ranked[0][1]) < 2 or len(ranked) > 1 and len(ranked[0][1]) <= len(ranked[1][1]):
        return None
    spelled, paths = ranked[0]
    # One scan adds a stray "X" to the street. Most do not.
    address = max(spelled, key=spelled.count)
    return f"{name.capitalize()}'s address is **{address}**.", paths


def is_not_one(question: str, reply: str) -> bool:
    """True when the reply to an address question holds no street or place.

    "Leo's address: 7730021145 A3" is a form number.
    """
    if not asks(question):
        return False
    if _INDIA.search(question) and _US_ZIP.search(reply):
        return True
    asked = {word.casefold() for word in re.findall(r"[^\W\d_]+", question)}
    places = {
        word.casefold()
        for word in re.findall(r"[^\W\d_]{3,}", reply)
        if word.casefold() not in asked | _FILLER
    }
    return bool(re.search(r"\d", reply)) and not places
