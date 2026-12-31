"""Find when each indexed document expires, for the bell and macOS alerts.

Everything here is deterministic: a missed renewal is costly, and the local model
has already shown it will misread dates it is handed.
"""

from __future__ import annotations

import calendar
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from pathlib import Path

from cogdex import travel
from cogdex.dates import _scan, _settle, date_order

# The label and then its date, within a short window: OCR often puts the value on
# the next line ("Expiration Date\n14OCT2028"), and bilingual passports put a whole
# French/Spanish label in between.
_LABEL = re.compile(
    r"date\s+of\s+expir(?:y|ation)|expir(?:ation|y)\s+date|expires?(?:\s+on)?|\bexp\b\.?\s*:?"
    r"|valid\s+from\s+\S+\s+(?:to|until|thru|through)|valid\s+(?:until|thru|through|to)|\buntil\b"
    r"|(?:policy|coverage)\s+period\s*:?\s*\S+\s+(?:to|until|thru|through|-)",
    re.IGNORECASE,
)
_WINDOW = 90

# Government forms print their own paperwork-approval expiry ("OMB No. 1651-0111
# Expiration Date: 07/31/2025"). That is the form's date, not the holder's.
_FORM_OMB = re.compile(r"OMB\b[^\n]{0,40}$", re.IGNORECASE)
# A visa annotation repeats the holder's passport expiry ("PP EXP 09MAR2032").
_OTHER_DOCUMENT = re.compile(r"(?:\bPP|passport)[^\S\n]*$", re.IGNORECASE)

# Visas print dates with no separators: "14OCT2028".
_COMPACT = re.compile(r"\b(\d{1,2})\s?([A-Za-z]{3})\s?(\d{4})\b")
_MONTH_ABBR = {calendar.month_abbr[i].lower(): i for i in range(1, 13)}

# Passport pages carry the checksummed value; nothing on the page overrides it.
_MRZ_EXPIRY = re.compile(r"Date of expiry:\s*(\d{4})-(\d{2})-(\d{2})")

SOON_DAYS = 180


@dataclass(frozen=True)
class Expiry:
    path: str
    name: str
    kind: str
    expires_on: date

    def days_left(self, today: date) -> int:
        return (self.expires_on - today).days

    def status(self, today: date) -> str:
        days = self.days_left(today)
        if days < 0:
            return "expired"
        return "soon" if days <= SOON_DAYS else "ok"

    def note(self, today: date) -> str | None:
        """Why this date matters. Passports need six months left to travel."""
        if self.kind != "Passport":
            return None
        days = self.days_left(today)
        if days < 0:
            return "This passport has expired. It cannot be used to travel."
        if days <= SOON_DAYS:
            return "Many countries require six months of validity to travel."
        return None


def _compact_dates(window: str) -> list[tuple[int, date]]:
    found = []
    for m in _COMPACT.finditer(window):
        month = _MONTH_ABBR.get(m[2].lower())
        if not month:
            continue
        try:
            found.append((m.start(), date(int(m[3]), month, int(m[1]))))
        except ValueError:
            continue
    return found


def _first_date(window: str, order: str) -> date | None:
    candidates = [
        (start, _settle(resolved, order).primary) for start, _, resolved in _scan(window)
    ]
    candidates += _compact_dates(window)
    return min(candidates)[1] if candidates else None


_LABEL_ALONE = re.compile(r"\s*(?:policy\s+)?(?:expiration|expiry)\s+date\s*", re.IGNORECASE)


def _dates_above_their_label(text: str, order: str) -> list[date]:
    """Expiry dates printed over the label, as on a car insurance card.

    "July 24, 2026 / Effective Date / January 24, 2027 / Expiration Date". Another
    label has to be set out the same way, or the date above could be anything.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    def only_a_date(at: int) -> date | None:
        if not 0 <= at < len(lines) or len(lines[at]) > 20:
            return None
        spans = [(start, end) for start, end, _ in _scan(lines[at])]
        return _first_date(lines[at], order) if spans == [(0, len(lines[at]))] else None

    return [
        when
        for at, line in enumerate(lines)
        if _LABEL_ALONE.fullmatch(line)
        and (when := only_a_date(at - 1))
        and not only_a_date(at + 1)
        and re.fullmatch(r"(?:effective|issue|start)\s+date", lines[at - 2], re.IGNORECASE)
        and only_a_date(at - 3)
    ]


def expiry_date(text: str) -> date | None:
    """The date a document expires, or None if it states none."""
    mrz = _MRZ_EXPIRY.search(text)
    if mrz:
        return date(int(mrz[1]), int(mrz[2]), int(mrz[3]))

    order = date_order(text)
    found: list[date] = []
    for m in _LABEL.finditer(text):
        before = text[max(0, m.start() - 40) : m.start()]
        if _FORM_OMB.search(before):
            continue
        if _OTHER_DOCUMENT.search(before) and not _MRZ_EXPIRY.search(text):
            continue
        when = _first_date(text[m.end() : m.end() + _WINDOW], order)
        if when:
            found.append(when)
    if not found:
        found = _dates_above_their_label(text, order)
    if not found:
        return None
    # A document repeats its expiry (printed field, stub, tear-off); an unrelated
    # date caught in a window rarely repeats. Ties go to the later date.
    counts = Counter(found)
    return max(counts, key=lambda d: (counts[d], d))


def _kind(name: str, text: str) -> str:
    probe = f"{name} {text[:2000]}".lower()
    if "i797" in probe or "i-797" in probe or "notice of action" in probe:
        return "Approval notice (I-797)"
    if "visa" in probe:
        return "Visa"
    if "passport" in probe:
        return "Passport"
    if "licence" in probe or "license" in probe:
        return "Driver's licence"
    if "insurance" in probe:
        return "Insurance"
    return "Document"


def _display_name(path: str) -> str:
    """ "DylanWalter_Hayes_DriversLicence.pdf" -> "Dylan Walter Hayes Drivers Licence"."""
    spaced = re.sub(r"[_-]+", " ", Path(path).stem)
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", spaced)
    spaced = re.sub(r"(?<=[a-z]{2})(?=(?:19|20)\d\d\b)", " ", spaced).strip()
    # "106 Drivers Licence Leo": a scan number says nothing. A year does.
    return re.sub(r"^(?!(?:19|20)\d\d\b)\d{1,4}\s+(?=[A-Za-z]{2})", "", spaced)


# "Which of our documents expire in the next 12 months?", "What expires this year?",
# "Has anything expired?". A question about one named document goes to the model.
_LISTS_EXPIRIES = re.compile(
    r"\b(?:which|what|list|show|any|anything|everything|all)\b[^?]*\b(?:expir\w*|renew\w*)",
    re.IGNORECASE,
)
_ONE_DOCUMENT = re.compile(
    r"\b(?:my|our|the|his|her|their|\w+'s)\s+(?:\w+\s+)?"
    r"(?:passport|visa|licen[cs]e|card|policy|insurance|certificate)\b",
    re.IGNORECASE,
)
_KIND_WORDS = (
    (re.compile(r"\bpassports\b", re.IGNORECASE), "Passport"),
    (re.compile(r"\bvisas\b", re.IGNORECASE), "Visa"),
    (re.compile(r"\blicen[cs]es\b", re.IGNORECASE), "Driver's licence"),
    (re.compile(r"\binsurance\b|\bpolicies\b", re.IGNORECASE), "Insurance"),
)
_SPAN = re.compile(
    r"\b(?:next|coming|within(?:\s+the\s+next)?)\s+(\d+|a|one|two|three|six)?\s*"
    r"(day|week|month|year)s?\b",
    re.IGNORECASE,
)
_WORD_NUMBERS = {"a": 1, "one": 1, "two": 2, "three": 3, "six": 6}


def lists_expiries(question: str) -> bool:
    return bool(_LISTS_EXPIRIES.search(question)) and not _ONE_DOCUMENT.search(question)


def _kinds(question: str) -> set[str]:
    return {kind for pattern, kind in _KIND_WORDS if pattern.search(question)}


def _window(question: str, today: date) -> tuple[date | None, str]:
    """The last day a listing question covers, and how to say it."""
    if re.search(r"\bthis year\b", question, re.IGNORECASE):
        return date(today.year, 12, 31), f"by the end of {today.year}"
    span = _SPAN.search(question)
    if not span:
        return None, ""
    count = span[1] or "1"
    amount = int(count) if count.isdigit() else _WORD_NUMBERS[count.lower()]
    unit = span[2].lower()
    days = {"day": 1, "week": 7, "month": 30, "year": 365}[unit] * amount
    if unit == "month":
        month = today.month - 1 + amount
        year = today.year + month // 12
        last = min(today.day, calendar.monthrange(year, month % 12 + 1)[1])
        end = date(year, month % 12 + 1, last)
    elif unit == "year":
        try:
            end = today.replace(year=today.year + amount)
        except ValueError:  # 29 February
            end = today.replace(year=today.year + amount, day=28)
    else:
        end = date.fromordinal(today.toordinal() + days)
    plural = unit if amount == 1 else f"{unit}s"
    return end, f"in the next {amount} {plural}" if amount != 1 else f"in the next {unit}"


_IN_MONTH = re.compile(
    rf"\b(?:in|during)\s+(?:(?P<month>{'|'.join(calendar.month_name[1:])})\s+)?(?P<year>20\d\d)\b",
    re.IGNORECASE,
)


def _month_or_year(question: str) -> tuple[date, date, str] | None:
    """The first and last day of "in January 2027" or "in 2027", and how to say it."""
    asked = _IN_MONTH.search(question)
    if not asked:
        return None
    year = int(asked["year"])
    if not asked["month"]:
        return date(year, 1, 1), date(year, 12, 31), f"in {year}"
    month = [name.casefold() for name in calendar.month_name].index(asked["month"].casefold())
    last = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last), f"in {calendar.month_name[month]} {year}"


def _time_left(days: int) -> str:
    if days < 0:
        return "Expired"
    if days == 0:
        return "Today"
    if days < 45:
        return f"In {days} day{'s' if days != 1 else ''}"
    months = round(days / 30.44)
    if months < 24:
        return f"In {months} months"
    return f"In {months // 12} years"


def answer(question: str, documents: dict[str, str], today: date) -> tuple[str, list[str]] | None:
    """Reply to "which documents expire…" from the same dates the alerts use.

    The model listed a passport five years out as "expiring in the next 12 months"
    and left out the insurance policies. Returns the reply and the files it used.
    """
    if not lists_expiries(question):
        return None
    found = find_expiries(documents)
    kinds = _kinds(question)
    if kinds:
        found = [e for e in found if e.kind in kinds]
    if not found:
        return "I couldn't find an expiry date in your indexed documents.", []
    wants_expired = bool(re.search(r"\b(?:has|have|already)\b[^?]*\bexpired\b", question, re.IGNORECASE))
    end, span = _window(question, today)
    during = _month_or_year(question)
    if during:
        first, last, when = during
        chosen = [e for e in found if first <= e.expires_on <= last]
        if not chosen:
            return f"I didn't find an expiry date {when} in your documents.", []
        lead = f"{_count(len(chosen))} of your documents {'has' if len(chosen) == 1 else 'have'} an expiry date {when}:"
    elif wants_expired:
        chosen = [e for e in found if e.days_left(today) < 0]
        lead = (
            f"{_count(len(chosen))} of your documents {'has' if len(chosen) == 1 else 'have'} expired:"
            if chosen
            else "None of your documents has expired."
        )
    else:
        upcoming = [e for e in found if e.days_left(today) >= 0]
        chosen = [e for e in upcoming if end is None or e.expires_on <= end]
        if span and not chosen:
            later = f" The next is {upcoming[0].name} on {upcoming[0].expires_on:%-d %B %Y}." if upcoming else ""
            return f"Nothing in your documents expires {span}.{later}", []
        lead = (
            f"{_count(len(chosen))} {'document expires' if len(chosen) == 1 else 'documents expire'} {span}:"
            if span
            else "Here is when each of your documents expires:"
        )
    if not chosen:
        return lead, []
    rows = "\n".join(
        f"| {e.name} | {e.kind} | {e.expires_on:%-d %b %Y} | {_time_left(e.days_left(today))} |"
        for e in chosen
    )
    table = "| Document | Type | Expires | Time left |\n| --- | --- | --- | --- |\n" + rows
    return f"{lead}\n\n{table}", list(dict.fromkeys(Path(e.path).name for e in chosen))


_POLICY_TERM = re.compile(
    r"\bpolicy\s+(?:expiration|expiry|period|term)\b|\b(?:expiration|expiry)\s+date\b",
    re.IGNORECASE,
)
_BETWEEN_TERM_DATES = re.compile(r"\s*(?:to|until|thru|through|-|–)?\s*", re.IGNORECASE)


def policy_end_date(text: str) -> date | None:
    """The date an insurance policy ends, or None if the page does not make it clear.

    ``text`` must be from an insurance document. Declarations pages print the labels
    in one column and the dates in another, so no label sits beside its date. The
    policy term still shows: a start date and then an end date six or twelve months
    later.
    """
    return expiry_date(text) or _policy_term_end(text)


def _policy_term_end(text: str) -> date | None:
    if not _POLICY_TERM.search(text):
        return None
    order = date_order(text)
    dates = [
        (start, end, _settle(resolved, order).primary) for start, end, resolved in _scan(text)
    ]
    ends = {
        last
        for (_, stop, first), (start, _, last) in pairwise(dates)
        if _BETWEEN_TERM_DATES.fullmatch(text[stop:start])
        and first.day == last.day
        and (last.year - first.year) * 12 + last.month - first.month in (6, 12)
    }
    return ends.pop() if len(ends) == 1 else None


def unlabelled_policy_end(text: str) -> date | None:
    """When a policy ends, if only its term shows it. None for anything else.

    Readers of the page, the model included, miss this date without help.
    """
    # insurance.py imports this module.
    from cogdex import insurance

    if expiry_date(text) or not insurance.classify(text):
        return None
    return _policy_term_end(text)


_ASKS_IF_EXPIRED = re.compile(
    r"^\W*(?:is|has|did|are|was)\b[^?]*\b(?P<state>expired|valid|current|active|run out|good)"
    r"(?:\s+(?:yet|now|today|already|still|right now))?\W*$",
    re.IGNORECASE,
)


def in_date_or_not(
    question: str, answer: str, documents: dict[str, str], citations: list[str], today: date
) -> str | None:
    """The reply to "Is Leo's passport expired?", worked out from the date in ``answer``.

    The model had the right date and wrote "not expired. It expires on December 26,
    which is today" on December 31. None unless the answer gives the end date of a
    document it cites.
    """
    asks = _ASKS_IF_EXPIRED.match(question)
    if not asks:
        return None
    order = date_order(answer)
    given = {_settle(resolved, order).primary for _, _, resolved in _scan(answer)}
    ends = {
        when
        for path, text in documents.items()
        if Path(path).name in citations and (when := expiry_date(text)) and when in given
    }
    if len(ends) != 1:
        return None
    when = ends.pop()
    days = (when - today).days
    is_so = (days < 0) == (asks["state"].lower() in ("expired", "run out"))
    if days < 0:
        ago = f"{-days} day{'s' if days != -1 else ''} ago"
        said = f"It expired on **{when:%-d %B %Y}**" + (f", {ago}." if days > -45 else ".")
    elif days == 0:
        said = f"It expires today, **{when:%-d %B %Y}**."
    else:
        said = f"It expires on **{when:%-d %B %Y}**."
    return f"{'Yes' if is_so else 'No'}. {said}"


def _count(n: int) -> str:
    words = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"]
    return words[n] if n < len(words) else str(n)


def find_expiries(documents: dict[str, str]) -> list[Expiry]:
    """Expiring documents, soonest first. ``documents`` maps path to full text."""
    found = []
    for path, text in documents.items():
        if travel.is_travel_history(text):
            continue
        kind = _kind(Path(path).name, text)
        when = expiry_date(text)
        if not when:
            when, kind = unlabelled_policy_end(text), "Insurance"
        if when:
            found.append(Expiry(path, _display_name(path), kind, when))
    return sorted(found, key=lambda e: e.expires_on)
