"""I-94 numbers and visa classes, read from the document and never from the model.

Asked for an I-94, the model described an H-1B worker as a B1/B2 visitor. A person's
status is copied from their own papers here, and an answer that names a class those
papers do not print is refused.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from cogdex import people, printed, travel
from cogdex.dates import dates_in
from cogdex.memory.semantic import is_relation_question, person_tokens

_I94 = re.compile(r"\bi[-\s]?94\b", re.IGNORECASE)
# The travel history is an I-94 record too. These ask for it.
_TRIPS = re.compile(
    r"\b(?:travel\w*|trips?|histor\w*|visit\w*|abroad|outside|ports?|entry|entries|enter\w*|"
    r"arriv\w*|depart\w*|left|leave|return\w*|last|recent|days?|times|(?:19|20)\d{2})\b",
    re.IGNORECASE,
)
_WRITING = re.compile(r"\b(?:draft|write|email|letter|explain|mean|means|difference)\b", re.IGNORECASE)
_NUMBER = re.compile(r"\b(?:number|no|num|#)(?:\b|$)", re.IGNORECASE)

_RECORD = re.compile(
    r"\bI-?94(?:[^\S\n]*(?:record[^\S\n]*)?(?:#|number|no\b\.?)|\)[^\S\n]*(?:record[^\S\n]*)?number)[^\S\n]*:?\s*"
    r"(\d{9}[^\S\n]?[A-Z]\d|\d{11})\b",
    re.IGNORECASE,
)
_NAME = re.compile(r"^NAME:?[^\S\n]+([^\n]+)", re.MULTILINE)
_VALID = re.compile(r"valid\s+from\s+(\S+)\s+(?:until|to)\s+(\S+)", re.IGNORECASE)

# OCR reads the 1 in H1B as a capital I.
_CLASS = re.compile(
    r"\b(?:B-?[12]|E-?[123]|F-?[12]|H-?[1I]B1?|H-?2[AB]|H-?[34]|J-?[12]|K-?[1-4]|L-?[1I][AB]?|L-?2|"
    r"M-?[12]|O-?[123]|P-?[1-4]S?|R-?[12]|TN|TD)\b"
)
_CLASS_LABEL = re.compile(r"\bclass\b(?:[^\S\n]+of[^\S\n]+admission)?[^\S\n]*:?", re.IGNORECASE)
_ASKS_CLASS = re.compile(
    r"\b(?:type|kind|class|category|status|which|what)\b.*\bvisa\b|"
    r"\bvisa\b.*\b(?:type|kind|class|category|status)\b|\bimmigration status\b",
    re.IGNORECASE,
)
_OTHER_DETAIL = re.compile(
    r"\b(?:expir\w*|number|valid|until|when|where|issued?|date|petitioner|employer)\b", re.IGNORECASE
)
_ABOUT_STATUS = re.compile(
    r"\bvisas?\b|\bstatus\b|\bi[-\s]?(?:94|797)\b|\bimmigra\w*|\bpetition\w*", re.IGNORECASE
)

NOTE = "Each time you enter the US you get a new I-94. The latest one is at i94.cbp.dhs.gov."


@dataclass(frozen=True)
class Record:
    path: str
    number: str
    holder: str
    visa_class: str | None
    starts: date | None
    ends: date | None


def classes(text: str) -> set[str]:
    """Visa classes ``text`` names, as "H1B". A form's list of every class is skipped."""
    found: set[str] = set()
    for line in text.splitlines():
        named = {
            re.sub(r"(?<=[HL])I", "1", match[0].replace("-", "")) for match in _CLASS.finditer(line)
        }
        if len(named) <= 2:
            found |= named
    return found


def _labelled_class(text: str) -> str | None:
    """The class printed beside or under a "Class" label, if they all agree."""
    found: set[str] = set()
    for label in _CLASS_LABEL.finditer(text):
        for line in text[label.end() :].split("\n")[:3]:
            named = classes(line)
            if named:
                found |= named
                break
    return found.pop() if len(found) == 1 else None


def _holder(path: str, text: str) -> str:
    return printed.holder("approval", text) or people._document_holder(path, text) or ""


def _belongs(path: str, text: str, asked: set[str]) -> bool:
    names = f"{_holder(path, text)} {people._document_holder(path, text) or ''}"
    return bool(asked & {part.casefold() for part in names.split()})


def _own(question: str, documents: dict[str, str]) -> dict[str, str]:
    asked = {token.casefold() for token in person_tokens(question)}
    if not asked or is_relation_question(question):
        return {}
    return {path: text for path, text in documents.items() if _belongs(path, text, asked)}


def is_someone_elses(question: str, path: str, documents: dict[str, str]) -> bool:
    """True when the question names one person on file and ``path`` is another's."""
    known = people._people_on_file(documents)
    asked = {token.casefold() for token in person_tokens(question)} & known
    holder = (people._document_holder(path, documents.get(path, "")) or "").casefold()
    return bool(asked) and holder in known and holder not in asked


def _record(path: str, text: str) -> Record | None:
    if travel.is_travel_history(text):
        return None
    found = _RECORD.search(text)
    if not found:
        return None
    # The tear-off part of an I-797 repeats the name and dates under the number.
    near = text[found.end() : found.end() + 300]
    name = _NAME.search(near)
    valid = _VALID.search(near)
    dates = [dates_in(part, text) for part in valid.groups()] if valid else []
    starts, ends = (d[0] if d else None for d in dates) if dates else (None, None)
    return Record(
        path=path,
        number=found[1],
        holder=printed._title(printed._last_first(name[1].strip())) if name else _holder(path, text),
        visa_class=_labelled_class(text),
        starts=starts,
        ends=ends,
    )


def _i94_answer(question: str, documents: dict[str, str]) -> tuple[str, list[str], str | None] | None:
    if not _I94.search(question) or _WRITING.search(question):
        return None
    wants_number = bool(_NUMBER.search(question))
    if not wants_number and _TRIPS.search(question):
        return None
    named = bool(person_tokens(question))
    pool = _own(question, documents) if named else documents
    newest: dict[str, Record] = {}
    for path, text in pool.items():
        record = _record(path, text)
        if record is None:
            continue
        kept = newest.get(record.holder.casefold())
        if kept is None or (record.ends or date.min) > (kept.ends or date.min):
            newest[record.holder.casefold()] = record
    if not newest:
        # A list of trips, or a passport number, is not an I-94 number.
        return ("", [], None) if wants_number else None
    lines = []
    for record in newest.values():
        whose = f"{record.holder}'s I-94 number" if record.holder else "The I-94 number"
        line = f"{whose} is **{record.number}**."
        if record.visa_class:
            line += f" The class is **{record.visa_class}**."
        if record.starts and record.ends:
            line += f" It is valid from {record.starts:%-d %B %Y} to **{record.ends:%-d %B %Y}**."
        lines.append(line)
    return "\n\n".join(lines), [Path(r.path).name for r in newest.values()], NOTE


def _class_answer(question: str, documents: dict[str, str]) -> tuple[str, list[str], str | None] | None:
    if not _ASKS_CLASS.search(question) or _OTHER_DETAIL.search(question) or _WRITING.search(question):
        return None
    found = {
        path: visa_class
        for path, text in _own(question, documents).items()
        if (visa_class := _labelled_class(text))
        and re.search(r"\bvisa\b|\bnonimmigrant\b|\bI-?797", text, re.IGNORECASE)
    }
    if len(set(found.values())) != 1:
        return None
    path, visa_class = next(iter(found.items()))
    holder = _holder(path, documents[path])
    return f"{holder}'s visa type is **{visa_class}**.", [Path(p).name for p in found], None


def answer(question: str, documents: dict[str, str]) -> tuple[str, list[str], str | None] | None:
    """The reply, its files and a note. An empty reply means no document gives it."""
    return _i94_answer(question, documents) or _class_answer(question, documents)


def invents_a_class(
    question: str, reply: str, documents: dict[str, str], citations: Iterable[str], facts: Iterable[dict]
) -> bool:
    """True when the reply names a visa class the person's own papers do not print."""
    if not _ABOUT_STATUS.search(f"{question} {reply}"):
        return False
    given = classes(reply) - classes(question)
    if not given:
        return False
    names = set(citations)
    cited = {path: text for path, text in documents.items() if Path(path).name in names}
    source = _own(question, documents) or cited or documents
    supported: set[str] = set()
    for path, text in source.items():
        supported |= classes(text) | classes(re.sub(r"[_\W]+", " ", Path(path).stem))
    for fact in facts:
        supported |= classes(str(fact.get("object") or ""))
    return bool(given - supported)
