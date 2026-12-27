"""Deterministic date resolution for prompt grounding.

Local models reliably botch date arithmetic: they subtract years to get an age
even when the birthday has not happened yet, and they call a future expiry date
"expired". So every date literal in the retrieved context is parsed and measured
here, and the results are handed to the model as plain text to read off.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

_MONTHS: dict[str, int] = {}
for _i in range(1, 13):
    _MONTHS[calendar.month_name[_i].lower()] = _i
    _MONTHS[calendar.month_abbr[_i].lower()] = _i

_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_NUMERIC = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b")
_DAY_MONTH = re.compile(r"\b(\d{1,2})[\s/-]+([A-Za-z]{3,9})[\s/-]+(\d{4})\b")
_MONTH_DAY = re.compile(r"\b([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})\b")

# A US state and ZIP ("Austin, TX 78704"), dollar amounts, and US forms.
_US_DOCUMENT = re.compile(
    r"\b[A-Z]{2}\s+\d{5}(?:-\d{4})?\b|\$\s?\d|\bUnited States\b|\bU\.S\.A?\.?|\bUSA\b|"
    r"\bForm 1040\b|\bSocial Security\b"
)
# Issued by the US government, whose forms write MM/DD/YYYY. This outranks a country
# named on them: a green card also says "Country of Birth India".
_US_GOVERNMENT = re.compile(
    r"\bPermanent Resident\b|\bUSCIS\b|\bHomeland Security\b|\bEmployment Authorization\b|"
    r"\bInternal Revenue Service\b|\bForm (?:I-\d{2,3}|W-?2|1099)\b|\bI-797[A-Z]?\b",
    re.IGNORECASE,
)
_DAY_FIRST_DOCUMENT = re.compile(
    r"\bIndia\b|\bIND\b|\u20b9|\bRs\.?\s?\d|\bUnited Kingdom\b|\bAustralia\b"
)

MIN_YEAR = 1900
MAX_YEAR = 2100
MAX_DATES = 12


@dataclass(frozen=True)
class ResolvedDate:
    literal: str
    primary: date
    # Set only when the literal reads as a valid date under both day/month
    # orders, e.g. "05/09/1985". Passport OCR mixes DD/MM and MM/DD documents,
    # so the ambiguity is surfaced rather than silently guessed.
    alternate: date | None = None


def _build(year: int, month: int, day: int) -> date | None:
    if not MIN_YEAR <= year <= MAX_YEAR:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _scan(text: str) -> list[tuple[int, int, ResolvedDate]]:
    found: list[tuple[int, int, ResolvedDate]] = []

    for m in _ISO.finditer(text):
        parsed = _build(int(m[1]), int(m[2]), int(m[3]))
        if parsed:
            found.append((m.start(), m.end(), ResolvedDate(m[0], parsed)))

    for m in _NUMERIC.finditer(text):
        first, second, year = int(m[1]), int(m[2]), int(m[3])
        day_first = _build(year, second, first)
        month_first = _build(year, first, second)
        # Day-first is the primary reading: it is the majority convention
        # worldwide and matches the Indian documents this indexes most often.
        primary = day_first or month_first
        if not primary:
            continue
        alternate = month_first if day_first and month_first != day_first else None
        found.append((m.start(), m.end(), ResolvedDate(m[0], primary, alternate)))

    for pattern, order in ((_DAY_MONTH, "dm"), (_MONTH_DAY, "md")):
        for m in pattern.finditer(text):
            day, name = (m[1], m[2]) if order == "dm" else (m[2], m[1])
            month = _MONTHS.get(name.lower())
            if not month:
                continue
            parsed = _build(int(m[3]), month, int(day))
            if parsed:
                found.append((m.start(), m.end(), ResolvedDate(m[0], parsed)))

    found.sort(key=lambda item: (item[0], -item[1]))
    kept: list[tuple[int, int, ResolvedDate]] = []
    covered = -1
    for start, end, resolved in found:
        if start >= covered:
            kept.append((start, end, resolved))
            covered = end
    return kept


def _infer_order(text: str) -> str | None:
    """Guess whether a document writes numeric dates day-first or month-first.

    A date is self-revealing when one component exceeds 12: "07/22/2025" can only
    be month-first. Documents are internally consistent, so one such date settles
    the reading of every ambiguous date beside it — which is how a Texas licence
    reading "Exp: 09/11/2028" resolves to September rather than November.
    """
    day_first = month_first = 0
    for m in _NUMERIC.finditer(text):
        first, second, year = int(m[1]), int(m[2]), int(m[3])
        as_day_first = _build(year, second, first)
        as_month_first = _build(year, first, second)
        if as_day_first and not as_month_first:
            day_first += 1
        elif as_month_first and not as_day_first:
            month_first += 1

    if day_first > month_first:
        return "dmy"
    if month_first > day_first:
        return "mdy"
    # No date gives itself away, so go by the country the document is from: a Texas
    # policy reading "08/01/2027" means 1 August, an Indian form means 8 January.
    if _US_GOVERNMENT.search(text):
        return "mdy"
    us = len(_US_DOCUMENT.findall(text))
    day_first_country = len(_DAY_FIRST_DOCUMENT.findall(text))
    if us > day_first_country:
        return "mdy"
    if day_first_country > us:
        return "dmy"
    return None


def _months_between(earlier: date, later: date) -> tuple[int, int]:
    months = (later.year - earlier.year) * 12 + (later.month - earlier.month)
    if later.day < earlier.day:
        months -= 1
    return divmod(max(months, 0), 12)


def _plural(value: int, unit: str) -> str:
    return f"{value} {unit}" if value == 1 else f"{value} {unit}s"


def _span(years: int, months: int) -> str:
    if not years and not months:
        return "today"
    parts = [_plural(years, "year")] if years else []
    if months or not years:
        parts.append(_plural(months, "month"))
    return " ".join(parts)


def describe(value: date, today: date) -> str:
    if value == today:
        return "today"
    if value < today:
        years, months = _months_between(value, today)
        # For a birth date this year count is the person's age exactly.
        return f"{_span(years, months)} ago, so a person born then is {_plural(years, 'year')} old"
    years, months = _months_between(today, value)
    return f"{_span(years, months)} from now, so it has not passed yet"


def _settle(resolved: ResolvedDate, order: str | None) -> ResolvedDate:
    """Resolve an ambiguous date using the order its own document writes in."""
    if resolved.alternate is None or order is None:
        return resolved
    primary = resolved.alternate if order == "mdy" else resolved.primary
    return ResolvedDate(resolved.literal, primary)


def dates_in(text: str) -> list[date]:
    """Every date literal in ``text``, read in the order its document writes dates."""
    order = _infer_order(text)
    return [_settle(resolved, order).primary for _, _, resolved in _scan(text)]


def plausible_dates(text: str) -> list[date]:
    """Every reading of a date literal, including the other order of 05/10/2023.

    An answer has no document of its own to settle the order, so either reading
    may be the one a source document printed.
    """
    found: list[date] = []
    for _, _, resolved in _scan(text):
        found.append(resolved.primary)
        if resolved.alternate is not None:
            found.append(resolved.alternate)
    return found


_LABEL_CHARS = 48


def _label_before(text: str, start: int) -> str:
    """The field name printed before a date: on its line, else the line above."""
    line_start = text.rfind("\n", 0, start) + 1
    label = text[line_start:start].strip(" \t:-/|")
    if not label and line_start:
        above_start = text.rfind("\n", 0, line_start - 1) + 1
        above = text[above_start : line_start - 1].strip(" \t:-/|")
        if above and not any(char.isdigit() for char in above):
            label = above
    label = re.sub(r"\s+", " ", label)
    if not re.search(r"[A-Za-z]{3}", label):
        return ""
    return label[-_LABEL_CHARS:].lstrip()


def reference_block(text: str, today: date) -> str:
    """Render a DATE REFERENCE block for every date literal found in ``text``.

    Returns an empty string when the text holds no parseable dates.
    """
    order = _infer_order(text)
    seen: dict[str, tuple[ResolvedDate, str]] = {}
    for start, _, resolved in _scan(text):
        if resolved.literal not in seen:
            seen[resolved.literal] = (_settle(resolved, order), _label_before(text, start))
        if len(seen) >= MAX_DATES:
            break

    if not seen:
        return ""

    lines = []
    for resolved, label in seen.values():
        # The field name keeps "Date of issue" from being read as the birth date
        # listed beside it.
        labelled = f" [{label}]" if label else ""
        line = (
            f'- "{resolved.literal}"{labelled} = {resolved.primary:%d %B %Y} '
            f"({describe(resolved.primary, today)})"
        )
        if resolved.alternate:
            line += (
                f"; if that document writes dates month-first it is instead "
                f"{resolved.alternate:%d %B %Y} "
                f"({describe(resolved.alternate, today)})"
            )
        lines.append(line)

    return "DATE REFERENCE (already calculated for you, do not do date maths yourself):\n" + "\n".join(
        lines
    )
