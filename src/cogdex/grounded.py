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
from itertools import pairwise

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


_SPELLED_OUT = re.compile(r"\b((?:[A-Z][a-z]+\s+){1,5}[A-Z][a-z]+)\s+\(([A-Z]{2,6})\)")


def in_initials(answer: str, printed: str) -> str:
    """"AGI" for "Adjusted Gross Income (AGI)", when the page prints only "AGI"."""

    def short(match: re.Match[str]) -> str:
        initials = "".join(word[0] for word in match[1].split())
        if initials.endswith(match[2]) and re.search(rf"\b{match[2]}\b", printed):
            before = " ".join(match[1].split()[: len(initials) - len(match[2])])
            return f"{before} {match[2]}".strip()
        return match[0]

    return _SPELLED_OUT.sub(short, answer)


def printed_in_two(name: str, printed: str) -> bool:
    """"FERNA LUNDEN" on the page is the "Fernalunden" on every other document."""
    if len(name) < 8:
        return False
    whole = name.casefold()
    words = re.findall(r"[^\W\d_]+", printed.casefold())
    return any(first + second == whole for first, second in pairwise(words) if min(len(first), len(second)) > 2)


def is_a_bare_word_from_nowhere(answer: str, printed: str) -> bool:
    """"Paris", asked for the capital of France, with no page that says so."""
    words = re.findall(r"[^\W\d_]{3,}", answer)
    if not words or not all(word[0].isupper() for word in words) or len(answer.split()) > 3 or re.search(r"\d", answer) or words[0].casefold() in {"yes", "none", "not"}:
        return False
    known = {word.casefold() for word in re.findall(r"[^\W\d_]{3,}", printed)}
    return not any(word.casefold() in known for word in words)


_MEASURED = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s?(mg|mcg|ml|iu|kwh|lbs?|kg)\b", re.IGNORECASE)


def unprinted_measures(answer: str, printed: str) -> list[str]:
    """"40 mg" where the page has "10mg", and a 40 in somebody's address."""
    real = {(number, unit.casefold()) for number, unit in _MEASURED.findall(printed)}
    # A table may keep the unit in its heading.
    units = {unit for _, unit in real}
    return [
        f"{number} {unit}"
        for number, unit in _MEASURED.findall(answer)
        if (number, unit.casefold()) not in real and (unit.casefold() in units or unit.casefold() in {"mg", "mcg", "ml", "iu"})
    ]


_DATED = re.compile(r"\b(?:expires?|expired|issued|due|valid until)\s+(?:on\s+)?\**([A-Z]{0,3}\d[\w-]{5,})\**\s*\.?\s*$", re.IGNORECASE)


_ASKS_SSN = re.compile(r"^\W*(?:what|whats|tell|give|show)\b.*\b(?:ssn|social security(?: number| no\.?)?)\W*$", re.IGNORECASE)


def is_not_an_ssn(question: str, answer: str) -> bool:
    """"Omar's Social Security number is 55120", which is the group number on a health card.

    Nine digits, or the last four of a masked one, is what such a number looks like.
    """
    if not _ASKS_SSN.search(question):
        return False
    given = [re.sub(r"\D", "", found) for found in re.findall(r"(?<!\w)[\dXx*\u2022][\dXx*\u2022 -]*\d(?!\w)", answer)]
    return bool(given) and not any(len(digits) in {4, 9} for digits in given)


_ASKS_ID = re.compile(r"\b(?:id|number|no|account|policy|member|group)\b", re.IGNORECASE)
_CODE = re.compile(r"(?<![\w$.,/-])[A-Z]{0,4}\d{3,}[A-Z\d]*(?![\w/-]|[.,]\d)")


def finish_numbers(question: str, answer: str, printed: str) -> str:
    """"W1234" where the card prints "W1234 56789". Half an ID looks whole.

    Only a number that has the same rest everywhere it is printed is finished.
    """
    if not _ASKS_ID.search(question):
        return answer

    def whole(found: re.Match[str]) -> str:
        code = found[0]
        rests = set()
        for line in printed.splitlines():
            for spot in re.finditer(rf"(?<![\w$.,/-]){re.escape(code)}(?![\w/-]|[.,]\d)((?:[ \t]\d{{3,}}\b(?![/.,-]\d))*)", line):
                labelled = re.search(r"\b(?:id|number|no|account|policy|member|group)\b|#", line[: spot.start()], re.IGNORECASE)
                rests.add(spot[1] if code[0].isalpha() or labelled else "")
        rest = next(iter(rests)) if len(rests) == 1 else ""
        # "Policy 4471 2027" is a number and a year.
        if not rest or re.search(r"\s(?:19|20)\d\d$", rest) or answer[found.end() :].startswith(rest):
            return code
        return code + rest

    return _CODE.sub(whole, answer)


def is_not_a_date(answer: str) -> bool:
    """"The licence expires on 12345678": a number read out as a day."""
    given = _DATED.search(answer.strip())
    return bool(given) and not plausible_dates(given[1]) and not _compact_dates(given[1])


def unsupported(answer: str, printed: str) -> list[str]:
    """What ``answer`` states that ``printed`` does not."""
    answer = in_initials(answer, printed)
    missing = _unprinted_dates(answer, _dates(printed)) + unprinted_measures(answer, printed)
    rest = _without_dates(answer)

    packed = re.sub(r"[\W_]", "", printed).upper()
    for code in _CODE.findall(rest):
        if not _ORDINAL.fullmatch(code) and re.sub(r"[\W_]", "", code).upper() not in packed:
            missing.append(code)
    missing += sorted(_numbers(_CODE.sub(" ", rest)) - _numbers(printed) - {""})

    words = {word.casefold() for word in re.findall(r"[^\W\d_]{2,}", printed)}
    for name in _NAME.finditer(rest):
        word = re.sub(r"['’]s$", "", name[0]).casefold()
        if word not in words | _COMMON and not printed_in_two(word, printed) and not _STARTS.search(rest[: name.start()]):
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
