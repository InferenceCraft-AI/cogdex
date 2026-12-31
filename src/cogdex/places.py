"""Keep one place's details from answering for another.

Asked for the wifi password at home, the model gave the cabin's: printed in the
documents, and wrong.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

_KINDS = {
    "home": r"home|house|apartment|apt|flat|condo|townhouse|residence",
    "cabin": r"cabin|cottage|chalet|lodge",
    "getaway": r"(?:lake|beach|summer|holiday|vacation|guest)[ -]?(?:house|home|place)",
    "work": r"office|work|workplace",
    "school": r"school|nursery|daycare|kindergarten",
    "gym": r"gym",
    "hotel": r"hotel|motel|hostel",
    "rental": r"airbnb|vrbo|rental",
    "shop": r"shop|store|warehouse",
    "storage": r"storage unit|storage locker",
}
# "getaway" first: a lake house is not the house.
_ORDER = ["getaway", *(kind for kind in _KINDS if kind != "getaway")]
_WHERE = r"(?:at|in|for|to)\s+(?:(?:the|my|our|your|a)\s+)?"
_PLACE = {
    kind: re.compile(rf"\b{_WHERE}(?:{words})\b(?!\s+(?:insurance|loan|policy|page|screen))", re.IGNORECASE)
    for kind, words in _KINDS.items()
}
_WORD = {kind: re.compile(rf"\b(?:{words})\b", re.IGNORECASE) for kind, words in _KINDS.items()}
# "at Greg's house"
_SOMEONES = re.compile(
    rf"\b(?:at|in|for)\s+(?:(?:my|our)\s+)?([^\W\d_]+)['’]s?\s+(?:place|{_KINDS['home']}|{_KINDS['cabin']})\b",
    re.IGNORECASE,
)


def _named(text: str, patterns: dict[str, re.Pattern[str]]) -> set[str]:
    found = set()
    for kind in _ORDER:
        if patterns[kind].search(text):
            found.add(kind)
            text = patterns[kind].sub(" ", text)
    return found


def _around(answer: str, question: str, page: str) -> str:
    """The lines the answer was read from, and those just above in the same block."""
    asked = {word.casefold() for word in re.findall(r"\w{3,}", question)}
    given = {word.casefold() for word in re.findall(r"\w{3,}", answer)} - asked
    lines = page.splitlines()
    kept: list[str] = []
    for at, line in enumerate(lines):
        if not given & {word.casefold() for word in re.findall(r"\w{3,}", line)}:
            continue
        for near in reversed(lines[max(0, at - 3) : at + 1]):
            if not near.strip():
                break
            kept.append(near)
    return "\n".join(kept)


def is_another_place(question: str, answer: str, pages: Iterable[str]) -> bool:
    """True when the answer was printed for a place other than the one asked about."""
    pages = list(pages)
    near = "\n".join(_around(answer, question, page) for page in pages)
    someone = _SOMEONES.search(question)
    if someone:
        # Beside the answer: "Call Greg about the boiler" does not make it Greg's.
        if re.search(rf"\b{re.escape(someone[1])}\b", near, re.IGNORECASE):
            return False
        asked: set[str] = set()
    else:
        asked = _named(question, _PLACE)
        if not asked or asked & _named("\n".join(pages), _WORD):
            return False
    return bool(_named(near, _PLACE) - asked)
