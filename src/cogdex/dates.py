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
from functools import lru_cache

_MONTHS: dict[str, int] = {}
for _i in range(1, 13):
    _MONTHS[calendar.month_name[_i].lower()] = _i
    _MONTHS[calendar.month_abbr[_i].lower()] = _i

_ISO = re.compile(r"\b(\d{4})([-/.])(\d{1,2})\2(\d{1,2})\b")
# "2028 March 31", as an I-94 prints it.
_YEAR_MONTH_DAY = re.compile(r"\b(\d{4})\s+([A-Za-z]{3,9})\s+(\d{1,2})\b(?!\s*,?\s*\d{4})")
_NUMERIC = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b")
_DAY_MONTH = re.compile(r"\b(\d{1,2})[\s/-]+([A-Za-z]{3,9})[\s/-]+(\d{4})\b")
_MONTH_DAY = re.compile(r"\b([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})\b")

# A US state and ZIP ("Austin, TX 78704"), dollar amounts, and US forms.
_US_DOCUMENT = re.compile(
    r"\b[A-Z]{2}\s+\d{5}(?:-\d{4})?\b|\$\s?\d|\bUnited States\b|\bUNITED STATES\b|\bU\.S\.A?\.?|\bUSA\b|"
    r"\bForm 1040\b|\bSocial Security\b"
)
# Issued by the US government, whose forms write MM/DD/YYYY. This outranks a country
# named on them: a green card also says "Country of Birth India".
_US_GOVERNMENT = re.compile(
    r"\bPermanent Resident\b|\bUSCIS\b|\bHomeland Security\b|\bEmployment Authorization\b|"
    r"\bInternal Revenue Service\b|\bForm (?:I-\d{2,3}|W-?2|1099)\b|\bI-797[A-Z]?\b",
    re.IGNORECASE,
)
# Issued in India, which writes DD/MM/YYYY. This outranks an address on the page: a
# passport renewed at a consulate prints "Houston, TX 77002, USA".
_INDIAN_GOVERNMENT = re.compile(
    r"\bRepublic of India\b|\bGovernment of India\b|\bGovt\.? of India\b|\bAadhaar\b|"
    r"\bUnique Identification Authority\b|\bPermanent Account Number\b|"
    r"\bElection Commission of India\b",
    re.IGNORECASE,
)
_INDIAN_STATE = (
    r"Andhra Pradesh|Arunachal Pradesh|Assam|Bihar|Chhattisgarh|Goa|Gujarat|Haryana|"
    r"Himachal Pradesh|Jharkhand|Karnataka|Kerala|Madhya Pradesh|Maharashtra|Manipur|"
    r"Meghalaya|Mizoram|Nagaland|New Delhi|Odisha|Puducherry|Punjab|Rajasthan|Sikkim|"
    r"Tamil Nadu|Telangana|Tripura|Uttar Pradesh|Uttarakhand|West Bengal"
)
# The dots in 03.12.2029 are themselves the European way of writing a date.
_DAY_FIRST_DOCUMENT = re.compile(
    r"\bIndia\b|\bINDIA\b|\bIND\b|\u20b9|\bRs\.?\s?\d|\bGSTIN\b|"
    r"\bNationality\W+(?i:Indian)\b|"
    rf"\b(?i:{_INDIAN_STATE})\b|"
    r"\bUnited Kingdom\b|\bUNITED KINGDOM\b|\bAustralia\b|\bAUSTRALIA\b|"
    r"\bMEXICANOS\b|\bDEUTSCHLAND\b|\bFRAN[CÇ]AISE\b|\bBRASIL\b|\bVI[EỆ]T NAM\b|\bNIGERIA\b|\bESPA[NÑ]A\b|"
    r"[\u00a3\u20ac]|\b\d{1,2}\.\d{1,2}\.\d{4}\b"
)
# The US and its territories. Nearly everywhere else writes the day first.
_MONTH_FIRST_REGIONS = {"US", "PR", "GU", "VI", "AS", "MP"}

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


@lru_cache(maxsize=1)
def _region() -> str | None:
    """The region set on this Mac, such as "US" or "IN"."""
    try:
        from Foundation import NSLocale
    except ImportError:  # not a Mac
        return None
    return NSLocale.currentLocale().countryCode()


def _usual_order() -> str:
    """How dates are written where this Mac is, for a page that gives no clue."""
    return "mdy" if _region() in _MONTH_FIRST_REGIONS else "dmy"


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
        parsed = _build(int(m[1]), int(m[3]), int(m[4]))
        if parsed:
            found.append((m.start(), m.end(), ResolvedDate(m[0], parsed)))

    for m in _YEAR_MONTH_DAY.finditer(text):
        month = _MONTHS.get(m[2].lower())
        parsed = _build(int(m[1]), month, int(m[3])) if month else None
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
    if _INDIAN_GOVERNMENT.search(text):
        return "dmy"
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


def date_order(text: str) -> str:
    """The order a whole document writes dates in, or this Mac's if it gives no clue."""
    return _infer_order(text) or _usual_order()


def dates_in(text: str, document: str | None = None) -> list[date]:
    """Every date literal in ``text``, read in the order its document writes dates.

    ``document`` is the whole page when ``text`` is only a piece of it.
    """
    order = date_order(document if document is not None else text)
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


def order_unclear(text: str) -> bool:
    """True if ``text`` has a date with two readings and nothing to choose by."""
    return _infer_order(text) is None and any(r.alternate for _, _, r in _scan(text))


def reference_block(text: str, today: date, document: str | None = None) -> str:
    """Render a DATE REFERENCE block for every date literal found in ``text``.

    ``document`` is the whole page when ``text`` is only a piece of it.

    Returns an empty string when the text holds no parseable dates.
    """
    order = _infer_order(text) or (_infer_order(document) if document else None)
    other = "month-first"
    if order is None and _usual_order() == "mdy":
        other = "day-first"
    seen: dict[str, tuple[ResolvedDate, str]] = {}
    for start, _, resolved in _scan(text):
        if resolved.literal not in seen:
            settled = _settle(resolved, order)
            if settled.alternate and other == "day-first":
                settled = ResolvedDate(settled.literal, settled.alternate, settled.primary)
            seen[resolved.literal] = (settled, _label_before(text, start))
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
                f"; if that document writes dates {other} it is instead "
                f"{resolved.alternate:%d %B %Y} "
                f"({describe(resolved.alternate, today)})"
            )
        lines.append(line)

    return "DATE REFERENCE (already calculated for you, do not do date maths yourself):\n" + "\n".join(
        lines
    )
