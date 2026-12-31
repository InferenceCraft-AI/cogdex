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

from cogdex.dates import dates_in, plausible_dates
from cogdex.expiry import _display_name
from cogdex.memory.semantic import _labeled_field
from cogdex.people import _FILENAME_NOT_A_NAME

# "bithday" is the spelling that showed up in the chat box.
_BIRTHDAY = r"(?:birth\s*days?|bithdays?|birtdays?|brithdays?|dobs?)"
_LISTS = re.compile(
    rf"\b(?:all|every|everyone(?:'s)?|list|show)\b[^?\n]{{0,60}}\b{_BIRTHDAY}\b"
    rf"|\b{_BIRTHDAY} that you know\b"
    r"|\bdates of birth\b",
    re.IGNORECASE,
)
# "Tell me birthdays you know", "what birthdays do you have?": birthdays, in the
# plural, and nothing that narrows them down to a person or a month.
_PLURAL = re.compile(r"\b(?:birth\s*days|bithdays|birtdays|brithdays|dobs)\b", re.IGNORECASE)
_ASKING = frozenset(
    "a about any are can could do documents files find for from get give got have hello hey hi i in is know "
    "known me my of on our please records remember saved see stored tell that the there thanks to u us we "
    "what whats what's which who whose would you your".split()
)
_ONE_PERSON = re.compile(r"\b[A-Za-z]+'s\s+birthday\b", re.IGNORECASE)
_SUMMARY_NAME = re.compile(r"^Full name:\s*(.+)$", re.MULTILINE)
_SUMMARY_DOB = re.compile(r"^Date of birth:\s*(\d{4}-\d{2}-\d{2})\s*$", re.MULTILINE)
_DOB_LABEL = re.compile(r"\b(?:date of birth|birth\s?date|dob)\b", re.IGNORECASE)
# The next date on the page is when a visa starts or a licence ends.
_OTHER_DATE = re.compile(
    r"\b(?:expir\w*|issued?|valid|effective|from|until|start\w*|end\w*|date of (?!birth)\w+)\b", re.IGNORECASE
)
_RUN_TOGETHER = re.compile(r"\b(\d{1,2})([A-Z]{3})(\d{4})\b", re.IGNORECASE)
_ANIMAL = re.compile(r"\b(?:rabies|veterinar\w+|canine|feline|microchip)\b", re.IGNORECASE)
_NAME = re.compile(r"[^\W\d_][^\W\d_.'-]*(?: [^\W\d_][^\W\d_.'-]*\.?){1,4}")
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
    if _LISTS.search(question):
        return True
    rest = _PLURAL.sub(" ", question.casefold().replace("\u2019", "'"))
    return bool(_PLURAL.search(question)) and set(re.findall(r"[\w']+", rest)) <= _ASKING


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
    if not match or _ANIMAL.search(text):
        return None
    born = _date_after(text[match.end() :], text)
    return (_holder(text, path), born) if born else None


def _date_after(rest: str, document: str) -> date | None:
    """The date beside a label, or on one of the two lines below it."""
    today = date.today()
    lines = rest.split("\n", 1)
    below = [line for line in lines[1].splitlines() if line.strip()][:2] if len(lines) > 1 else []
    for line in [lines[0], *below]:
        other = _OTHER_DATE.search(line)
        own = _RUN_TOGETHER.sub(r"\1 \2 \3", line[: other.start()] if other else line)
        for day in dates_in(own, document=document):
            if today.year - 120 <= day.year and day <= today:
                return day
        if other:
            return None
    return None


def _holder(text: str, path: str) -> str:
    """The name printed on the page, or else the one in the file's name."""
    full = _named(_labeled_field(text, r"Full name"))
    given = _GIVEN.search(text)
    surname = _SURNAME.search(text)
    parts = (
        (given.group(1), surname.group(1))
        if given and surname
        else (_labeled_field(text, r"Given names?"), _labeled_field(text, r"Surname"))
    )
    if not full and all(parts):
        full = " ".join(part.strip() for part in parts if part)
    full = full or _named(_labeled_field(text, r"(?m:^)[^\S\n]*(?:(?:Legal )?Name|Patient(?: name)?)"))
    if full:
        return full
    # "Birth Certificate Ava" is about Ava.
    words = [
        word
        for word in re.findall(r"[^\W\d_]{3,}", _display_name(path))
        if word.casefold() not in _FILENAME_NOT_A_NAME
    ]
    return " ".join(words) or _display_name(path)


def _named(value: str | None) -> str | None:
    return value if value and _NAME.fullmatch(value) else None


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
    # Twins share a birthday, a surname and sometimes a middle name.
    first = {re.findall(r"[A-Za-z]{3,}", item.name)[0].lower() for item in (left, right)}
    if not (a <= b or b <= a or (len(a & b) >= 2 and first <= a & b)):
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
    if "passport" in Path(current.path or "").name.lower():
        return current
    return max(current, challenger, key=lambda item: len(_tokens(item.name)))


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


_ASKS_A_BIRTHDAY = re.compile(r"\bbirth\s*da(?:y|te)\b|\bdate of birth\b|\bdob\b|\bwhen (?:was|were)\b.*\bborn\b", re.IGNORECASE)
_BIRTH = re.compile(r"birth|born|\bdob\b|naiss|nacim|geburt|naci", re.IGNORECASE)


def is_another_date(question: str, answer: str, documents: dict[str, str]) -> bool:
    """True when the birthday given is printed only beside some other label.

    "Registered: 03 Mar 2022" on a dog's microchip form was given as its birthday.
    """
    given = set(plausible_dates(answer)) - set(plausible_dates(question))
    if not _ASKS_A_BIRTHDAY.search(question) or len(given) != 1:
        return False
    labelled = False
    for text in documents.values():
        lines = [line for line in text.splitlines() if line.strip()]
        for at, line in enumerate(lines):
            if not given & set(plausible_dates(line)):
                continue
            if _BIRTH.search(" ".join(lines[max(0, at - 3) : at + 1])):
                return False
            if not re.match(r"\s*[^\W\d_][^:]{2,40}:\s*\S", line):
                return False
            labelled = True
    return labelled
