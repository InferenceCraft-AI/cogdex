"""Refuse an answer that states something the documents do not print.

The model is told never to invent a value, and still does: it called an H-1B worker a
B1/B2 visitor. So every name, number, date and code in an answer is looked up in the
documents it came from, and one that is not there means the answer is not given.

This cannot judge an ordinary word ("visitor"), or a printed value given to the wrong
field. Other checks cover the fields where that has happened.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable
from datetime import date

from cogdex.dates import _scan, plausible_dates, reference_block
from cogdex.expiry import _COMPACT, _compact_dates

_CODE = re.compile(r"(?<![\w-])(?=[\w-]*\d)(?=[\w-]*[^\W\d_])\w[\w-]*")
_ORDINAL = re.compile(r"\d+(?:st|nd|rd|th|s)", re.IGNORECASE)
_NUMBER = re.compile(r"\d[\d.,\u00a0]*")
_SHORT_DATE = re.compile(r"(?<![\d/.-])(\d{1,2})[/.-](\d{1,2})[/.-](\d{2})(?![\d/.-])")
_TABLE_RULE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")
# A capital after one of these only starts a sentence or a cell.
_NAME = re.compile(r"(?<![^\W\d_])[^\W\d_a-z][^\W\d_]{2,}(?:['’]s)?")
_STARTS = re.compile(r"(?:^|[.!?:|*#>\n(\"“-])\s*$")
_COMMON = {
    *(calendar.month_name[i].casefold() for i in range(1, 13)),
    *(calendar.month_abbr[i].casefold() for i in range(1, 13)),
    *(day.casefold() for day in calendar.day_name),
    "yes", "not", "usd", "the",
    # "Employer Identification Number (EIN)" for a printed "EIN".
    "identification",
    # Labels the model puts in a table's first column.
    "start", "end", "total", "status", "type", "name", "number", "amount", "date", "item",
    "until", "from", "valid", "expires", "expiry", "issued", "holder", "person", "document",
}

# Writing something new is not looking something up.
_WRITES = re.compile(
    r"\b(?:draft|compose|write|rewrite|reword|rephrase|brainstorm|translate|polish|proofread|"
    r"shorten|lengthen)\b|\bmake (?:it|this|that)\b|\b(?:shorter|longer|friendlier|(?:more|less) \w+)\W*$",
    re.IGNORECASE,
)


def is_lookup(question: str) -> bool:
    return not _WRITES.search(question)


def _numbers(text: str) -> set[str]:
    text = re.sub(r"(?<=\d)([.,]) (?=\d{3}\b)", r"\1", text)
    # "2,670" for a printed "2.670", "16" for the day in "4/16/2013".
    return {
        re.sub(r"\D", "", re.sub(r"[.,]00?$", "", run.rstrip("., \u00a0"))).lstrip("0")
        for run in _NUMBER.findall(text)
    }


def _short_dates(text: str) -> set[date]:
    """Every reading of "3/18/97": either order, either century."""
    found: set[date] = set()
    for a, b, year in _SHORT_DATE.findall(text):
        for month, day in ((int(a), int(b)), (int(b), int(a))):
            for century in (1900, 2000):
                try:
                    found.add(date(century + int(year), month, day))
                except ValueError:
                    continue
    return found


def _dates(text: str) -> set[date]:
    compact = {when for _, when in _compact_dates(text)}
    return {*plausible_dates(text), *compact, *_short_dates(text)}


def _unprinted_dates(answer: str, known: set[date]) -> list[str]:
    missing = [
        found.literal
        for _, _, found in _scan(answer)
        # 05/10/2027 has two readings, and either may be the printed one.
        if not {found.primary, found.alternate} & known
    ]
    return missing + [f"{when:%-d %b %Y}" for _, when in _compact_dates(answer) if when not in known]


def _without_dates(text: str) -> str:
    spans = [(start, end) for start, end, _ in _scan(text)]
    spans += [match.span() for match in _COMPACT.finditer(text)]
    for start, end in sorted(spans, reverse=True):
        text = f"{text[:start]} {text[end:]}"
    return text


def _is_row(line: str) -> bool:
    return bool(re.match(r"\s*(?:\||[-*•]\s|\d+[.)]\s)", line))


def _headings(lines: list[str]) -> set[int]:
    """Positions of table headings and the rules under them: the model's own words."""
    rules = {at for at, line in enumerate(lines) if "-" in line and _TABLE_RULE.fullmatch(line)}
    return rules | {at - 1 for at in rules if at}


def unsupported(answer: str, printed: str) -> list[str]:
    """What ``answer`` states that ``printed`` does not."""
    missing = _unprinted_dates(answer, _dates(printed))
    rest = _without_dates(answer)

    packed = re.sub(r"[\W_]", "", printed).upper()
    for code in _CODE.findall(rest):
        if not _ORDINAL.fullmatch(code) and re.sub(r"[\W_]", "", code).upper() not in packed:
            missing.append(code)
    missing += sorted(_numbers(_CODE.sub(" ", rest)) - _numbers(printed) - {""})

    words = {word.casefold() for word in re.findall(r"[^\W\d_]{2,}", printed)}
    for name in _NAME.finditer(rest):
        word = re.sub(r"['’]s$", "", name[0]).casefold()
        if word not in words | _COMMON and not _STARTS.search(rest[: name.start()]):
            missing.append(name[0])
    return missing


def checked(answer: str, sources: Iterable[str], question: str, today: date) -> str | None:
    """``answer`` without any row the sources do not bear out, or None to refuse it."""
    pages = [page for page in sources if page]
    # Ages and time left are worked out in code beside each date, not by the model.
    worked_out = [reference_block(page, today) for page in pages]
    printed = "\n".join([*pages, *worked_out, question, f"{today:%-d %B %Y}"])

    lines = answer.split("\n")
    headings = _headings(lines)
    kept: list[str] = []
    rows = dropped = extra = 0
    for at, line in enumerate(lines):
        if at in headings:
            kept.append(line)
            continue
        rows += _is_row(line)
        if not unsupported(line, printed):
            kept.append(line)
        elif _is_row(line):
            dropped += 1
        elif any(earlier.strip() for earlier in kept):
            # Working added under the answer. The answer itself is the first line.
            extra += 1
        else:
            return None
    if not dropped and not extra:
        return answer
    if dropped and dropped == rows:
        # Nothing under the heading is left; a full sentence above it may still do.
        kept = [line for at, line in enumerate(lines) if at not in headings and not _is_row(line)]
        text = "\n".join(kept).strip()
        return text if re.search(r"[.!]\W*$", text) else None
    dropped += extra
    what = "1 line" if dropped == 1 else f"{dropped} lines"
    return "\n".join(kept).strip() + (
        f"\n\nI left out {what} that I couldn't check against your documents."
    )
