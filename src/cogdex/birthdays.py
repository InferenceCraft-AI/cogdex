"""List every date of birth the index holds.

"Give me all the birthdays" used to reach the model with a handful of saved
notes, so people whose date of birth is only on a passport were left out.
The dates are printed on the documents, so the table is built here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from cogdex.dates import dates_in
from cogdex.expiry import _display_name

# "bithday" is the spelling that showed up in the chat box.
_BIRTHDAY = r"(?:birth\s*days?|bithdays?|birtdays?|brithdays?|dobs?)"
_LISTS = re.compile(
    rf"\b(?:all|every|everyone(?:'s)?|list|show)\b[^?\n]{{0,60}}\b{_BIRTHDAY}\b"
    rf"|\b{_BIRTHDAY} that you know\b"
    r"|\bdates of birth\b",
    re.IGNORECASE,
)
_ONE_PERSON = re.compile(r"\b[A-Za-z]+'s\s+birthday\b", re.IGNORECASE)
_SUMMARY_NAME = re.compile(r"^Full name:\s*(.+)$", re.MULTILINE)
_SUMMARY_DOB = re.compile(r"^Date of birth:\s*(\d{4}-\d{2}-\d{2})\s*$", re.MULTILINE)
_DOB_LABEL = re.compile(r"\b(?:date of birth|birth date)\b", re.IGNORECASE)
_GIVEN = re.compile(r"given names?\b[^\n]*?\s{2,}([A-Za-z][A-Za-z' -]+)", re.IGNORECASE)
_SURNAME = re.compile(r"\bsurname\b[^\n]*?\s{2,}([A-Za-z][A-Za-z' -]+)", re.IGNORECASE)
_FACT_PREDICATES = frozenset({"date of birth", "birthday", "dob"})


@dataclass(frozen=True)
class Birthday:
    name: str
    born: date
    path: str | None


def lists_birthdays(question: str) -> bool:
    """True when the question wants every birthday, not one person's."""
    if _ONE_PERSON.search(question) and not re.search(
        r"\b(?:all|every|everyone)\b", question, re.IGNORECASE
    ):
        return False
    return bool(_LISTS.search(question))


def answer(
    documents: dict[str, str],
    facts: list[dict] | None = None,
) -> tuple[str, list[str]]:
    """A markdown table of each person and their date of birth, and the files used."""
    found = _dedupe(_from_documents(documents) + _from_facts(facts or []))
    if not found:
        return "I couldn't find a date of birth in your indexed documents.", []
    found.sort(key=lambda item: item.name.lower())
    rows = "\n".join(
        f"| {_pretty(item.name)} | {item.born:%-d %B %Y} |" for item in found
    )
    table = "| Person | Date of birth |\n| --- | --- |\n" + rows
    lead = f"{_count(len(found))} {'date' if len(found) == 1 else 'dates'} of birth:"
    files = list(dict.fromkeys(Path(item.path).name for item in found if item.path))
    return f"{lead}\n\n{table}", files


def _from_documents(documents: dict[str, str]) -> list[Birthday]:
    found: list[Birthday] = []
    for path, text in documents.items():
        parsed = _from_summary(text) or _from_label(text, path)
        if parsed:
            name, born = parsed
            found.append(Birthday(name or _display_name(path), born, path))
    return found


def _from_summary(text: str) -> tuple[str, date] | None:
    if "PASSPORT DETAILS" not in text:
        return None
    block = text.split("\n\n", 1)[0]
    dob = _SUMMARY_DOB.search(block)
    if not dob:
        return None
    name = _SUMMARY_NAME.search(block)
    return (name.group(1).strip() if name else ""), date.fromisoformat(dob.group(1))


def _from_label(text: str, path: str) -> tuple[str, date] | None:
    match = _DOB_LABEL.search(text)
    if not match:
        return None
    parsed = dates_in(text[match.end() : match.end() + 48], document=text)
    if not parsed:
        return None
    given = _GIVEN.search(text)
    surname = _SURNAME.search(text)
    if given and surname:
        name = f"{given.group(1).strip()} {surname.group(1).strip()}"
    else:
        name = _display_name(path)
    return name, parsed[0]


def _from_facts(facts: list[dict]) -> list[Birthday]:
    found: list[Birthday] = []
    for fact in facts:
        if str(fact.get("predicate") or "").lower() not in _FACT_PREDICATES:
            continue
        raw = str(fact.get("object") or "")
        parsed = dates_in(raw)
        if not parsed and re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw.strip()):
            parsed = [date.fromisoformat(raw.strip())]
        if not parsed:
            continue
        subject = str(fact.get("subject") or "").strip()
        if subject:
            found.append(Birthday(subject, parsed[0], None))
    return found


def _tokens(name: str) -> set[str]:
    return {word.lower() for word in re.findall(r"[A-Za-z]{3,}", name)}


def _same_person(left: Birthday, right: Birthday) -> bool:
    a, b = _tokens(left.name), _tokens(right.name)
    if not a or not b:
        return False
    if not (a <= b or b <= a or len(a & b) >= 2):
        return False
    # A US form prints 08/04/1987; a passport machine line prints 1987-08-04.
    # Those are the same day, read from opposite ends.
    return left.born == right.born or _swapped(left.born, right.born)


def _swapped(left: date, right: date) -> bool:
    return (
        left.year == right.year
        and left.month == right.day
        and left.day == right.month
        and left.month != left.day
    )


def _prefer(current: Birthday, challenger: Birthday) -> Birthday:
    """Keep the passport row when the same person is also on a saved note."""
    if current.path and not challenger.path:
        return current
    if challenger.path and not current.path:
        return challenger
    if challenger.path and "passport" in Path(challenger.path).name.lower():
        return challenger
    return current


def _dedupe(items: list[Birthday]) -> list[Birthday]:
    kept: list[Birthday] = []
    for item in items:
        for index, prior in enumerate(kept):
            if _same_person(prior, item):
                kept[index] = _prefer(prior, item)
                break
        else:
            kept.append(item)
    return kept


def _pretty(name: str) -> str:
    return " ".join(part.capitalize() for part in name.split())


def _count(n: int) -> str:
    words = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"]
    return words[n] if n < len(words) else str(n)
