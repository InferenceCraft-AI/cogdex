"""Pair the amounts on a filled-in Form 1040 with the lines they are printed on.

Tax software draws the blank form first and the filled-in values afterwards, so the
PDF text layer holds every label, then a bare column of numbers. "4,675" ends up
hundreds of characters from "the amount you overpaid": search cannot find it and a
model cannot tell what it is. On the page the two share a row, so rows are rebuilt
from character positions and the main totals are written out as labelled lines.
"""

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass

# Only the return itself. Schedules say "Schedule 2 (Form 1040)" and quote the same
# wording ("your taxable income"), but their amounts are not the return's totals.
_FORM = re.compile(
    r"\b1040(?:-SR)?\s+U\.?S\.?\s+(?:Individual Income )?Tax Return"
    r"|\bForm\s+1040(?:-SR)?\s+\(20\d\d\)",
    re.IGNORECASE,
)
_SCHEDULE = re.compile(r"\bSchedule\s+\w+(?:-\w+)?\s+\(Form\s+1040", re.IGNORECASE)
_YEAR = re.compile(r"\bForm\s+1040(?:-SR)?\s+\((20\d\d)\)|\bJan\.\s*1\D{1,5}Dec\.\s*31,\s*(20\d\d)", re.IGNORECASE)

_OWED = "Amount you owe"

# Matched on the printed wording, not the line number: the IRS renumbers lines.
_TOTALS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Adjusted gross income (AGI)", re.compile(r"this is your adjusted gross income", re.IGNORECASE)),
    ("Taxable income", re.compile(r"this is your taxable income", re.IGNORECASE)),
    ("Total tax", re.compile(r"this is your total tax\b", re.IGNORECASE)),
    ("Federal income tax withheld", re.compile(r"add lines 25a through 25c", re.IGNORECASE)),
    ("Total payments", re.compile(r"these are your total payments", re.IGNORECASE)),
    ("Amount overpaid", re.compile(r"this is the amount you overpaid", re.IGNORECASE)),
    ("Tax refund amount (refunded to you)", re.compile(r"you want refunded to you", re.IGNORECASE)),
    (_OWED, re.compile(r"this is the amount you owe", re.IGNORECASE)),
)

# The amount is the last thing on its row, after the boxed line number.
_AMOUNT = re.compile(r"\s(\d{1,2}[a-z]?)\s+(\(?-?\$?\d[\d,]*(?:\.\d\d)?\)?)$")


@dataclass(frozen=True)
class Char:
    text: str
    left: float
    right: float
    bottom: float
    top: float


def page_chars(textpage) -> list[Char]:
    """Upright printable characters of a pypdfium2 text page, with their boxes."""
    import pypdfium2.raw as pdfium_c

    chars = []
    for index in range(textpage.count_chars()):
        text = textpage.get_text_range(index, 1)
        if not text.strip():
            continue
        # A diagonal "Preparer Copy" watermark drops stray letters into the rows.
        if abs(math.sin(pdfium_c.FPDFText_GetCharAngle(textpage, index))) > 0.05:
            continue
        left, bottom, right, top = textpage.get_charbox(index, loose=True)
        chars.append(Char(text, left, right, bottom, top))
    return chars


def rows(chars: Iterable[Char]) -> list[str]:
    """Rebuild printed rows, top to bottom, from characters in any order."""
    grouped: list[tuple[float, list[Char]]] = []
    for char in sorted(chars, key=lambda c: -(c.top + c.bottom)):
        middle = (char.top + char.bottom) / 2
        # Form rows are 12pt apart. Label and value fonts differ by a point or so.
        if grouped and grouped[-1][0] - middle <= 4:
            grouped[-1][1].append(char)
        else:
            grouped.append((middle, [char]))

    lines = []
    for _, members in grouped:
        members.sort(key=lambda c: c.left)
        line = ""
        previous = None
        for char in members:
            if previous and char.left - previous.right > 0.12 * (char.top - char.bottom):
                line += " "
            line += char.text
            previous = char
        # Dot leaders run between the label and the boxed line number.
        lines.append(re.sub(r"\s+", " ", re.sub(r"(?:\s*\.){3,}", " ", line)).strip())
    return lines


def is_return_page(text: str) -> bool:
    return bool(_FORM.search(re.sub(r"\s+", " ", text))) and not _SCHEDULE.search(text)


def totals(lines: list[str]) -> dict[str, str]:
    """Main totals printed on these rows, by plain-English name."""
    found: dict[str, str] = {}
    for index, line in enumerate(lines):
        for name, wording in _TOTALS:
            if name in found or not wording.search(line):
                continue
            amount = _AMOUNT.search(line)
            if not amount and name == _OWED:
                # This line's label runs to a second row, and the amount sits there.
                amount = _AMOUNT.search(" ".join(lines[index + 1 : index + 2]))
            if amount:
                found[name] = amount.group(2).replace("$", "")
    return found


def summary(pages: list[list[str]]) -> str:
    """A labelled block for the return's totals, or "" when none could be read."""
    found: dict[str, str] = {}
    year = None
    for lines in pages:
        for name, amount in totals(lines).items():
            found.setdefault(name, amount)
        match = _YEAR.search(" ".join(lines))
        if match and not year:
            year = match.group(1) or match.group(2)
    if not found:
        return ""
    heading = f"{year or ''} FEDERAL TAX RETURN TOTALS (Form 1040):".strip()
    # Printed order, so the refund follows the figures it comes from.
    return "\n".join([heading, *(f"{name}: ${found[name]}" for name, _ in _TOTALS if name in found)])


# "Tax return amount" is how people ask for the refund, or for what they owe.
_ASKS_RESULT = re.compile(
    r"\btax(?:es)? returns?\b.*\b(?:amount|how much)\b"
    r"|\b(?:amount|how much)\b.*\btax(?:es)? returns?\b"
    r"|\bowed?\b.*\b(?:tax|taxes|irs)\b|\b(?:tax|taxes|irs)\b.*\bowed?\b",
    re.IGNORECASE,
)
_NAMES_A_LINE = re.compile(
    r"\b(?:total|taxable|withh?eld|withholding|adjusted|agi|income|wages?|deductions?|credits?|property|state)\b",
    re.IGNORECASE,
)


# "Whats Maya's tax return?" wants the figure. "What is the date on my tax return?" does not.
_WHOSE = (
    r"^\W*(?:what(?:['\u2019]?s| is| was)|how much (?:is|was)|show(?: me)?)\s+"
    r"(?:my|our|(?:(?!(?:a|an|the|of|on|in|for|from|with|to)\b)[a-z]+\s+){0,2}[a-z]+['\u2019]?s)\s+"
    r"(?:20\d\d\s+)?(?:federal\s+)?"
)
_ASKS_RETURN = re.compile(
    _WHOSE + r"(?:income\s+)?tax(?:es)?\s+(?:returns?|refunds?)"
    r"(?:\s+amount)?(?:\s+(?:for|in|from)\s+20\d\d)?\W*$",
    re.IGNORECASE,
)


# Another total on the return, asked for by name and nothing else: "total tax on
# my hotel receipt" is not on a tax return.
_ASKS_TOTAL = re.compile(
    _WHOSE + r"(?P<line>adjusted gross income|agi|taxable income|total tax|total payments"
    r"|(?:federal\s+)?(?:income\s+)?tax(?:es)?\s+withheld)"
    r"(?:\s+(?:for|in)\s+20\d\d"
    r"|\s+(?:on|from|in)\s+(?:(?:my|our|the|his|her|their)\s+)?(?:20\d\d\s+)?(?:federal\s+)?tax(?:es)?\s+return"
    r"(?:\s+for\s+20\d\d)?)?\W*$",
    re.IGNORECASE,
)


def _total_asked(question: str) -> str | None:
    """The line of the return a question names, as the totals block spells it."""
    match = _ASKS_TOTAL.search(question)
    if not match:
        return None
    line = match["line"].casefold()
    if "withheld" in line:
        return "Federal income tax withheld"
    return "Adjusted gross income (AGI)" if line in ("agi", "adjusted gross income") else line.capitalize()


def asks_for_result(question: str) -> bool:
    """True for a refund-or-owed question that names no other line of the return."""
    if _ASKS_RETURN.search(question):
        return not re.search(r"\b(?:state|property)\b", question, re.IGNORECASE)
    return bool(_ASKS_RESULT.search(question)) and not _NAMES_A_LINE.search(question)


_HEADING = re.compile(r"^(?:(20\d\d) )?FEDERAL TAX RETURN TOTALS \(Form 1040\):", re.MULTILINE)
_OWN = re.compile(r"\b(?:i|my|we|our)\b", re.IGNORECASE)
# "Maya's" or "my wife's" asks about someone in particular.
_POSSESSIVE = re.compile(r"\b(?!what|how|that|it|here|there)[a-z]+['\u2019]s\b", re.IGNORECASE)


# "MAYA RIVERA & SAM RIVERA 123-45-6789", printed at the top of every schedule.
_FILERS = re.compile(r"^([A-Z][A-Z.'& -]+[A-Z])\s+[\dX*]{3}-[\dX*]{2}-[\dX*]{4}\s*$", re.MULTILINE)


def filers(text: str) -> list[str]:
    """Who filed the return. A dependent's name is not repeated from form to form."""
    lines = [re.sub(r"\s+", " ", line) for line in _FILERS.findall(text)]
    repeated = [line for line in dict.fromkeys(lines) if lines.count(line) > 1]
    if not repeated:
        return []
    most = max(repeated, key=lines.count)
    return [name.strip().title() for name in most.split("&") if name.strip()]


def named_result(question: str, documents: dict[str, str]) -> tuple[str, str] | None:
    """The refund or balance due on the return filed by the person asked about."""
    if not (asks_for_result(question) or _total_asked(question)) or _OWN.search(question):
        return None
    asked = set(re.findall(r"[a-z]+", re.sub(r"['\u2019]s\b", "", question.casefold())))
    theirs = {}
    for path, text in documents.items():
        if not _HEADING.search(text):
            continue
        names = filers(text)
        given = {name.split()[0].casefold() for name in names}
        parts = {part.casefold() for name in names for part in name.split()}
        # "Maya's son's return" is not Maya's.
        owners = {o.casefold() for o in re.findall(r"\b([a-z]+)['\u2019]s\b", question, re.IGNORECASE)}
        if any(g in asked or f"{g}s" in asked for g in given) and owners <= parts | {"what", "how"}:
            theirs[path] = (text, " and ".join(names))
    found = _result(question, [{"source_path": p, "content": t} for p, (t, _) in theirs.items()])
    if not found:
        return None
    which, result, source = found
    return f"The {which} for {theirs[source][1]} shows {result}.", source


def result_answer(question: str, chunks: list[dict]) -> tuple[str, str] | None:
    """The refund or balance due, and its source path, when the model gave up.

    Only for "my" and "our" questions with one matching return: with two on file
    there is no telling whose is meant.
    """
    if not (asks_for_result(question) or _total_asked(question)) or not _OWN.search(question) or _POSSESSIVE.search(question):
        return None
    found = _result(question, chunks)
    return (f"Your {found[0]} shows {found[1]}.", found[2]) if found else None


def _result(question: str, chunks: list[dict]) -> tuple[str, str, str] | None:
    """Which return, what it came to, and its path, when only one return fits."""
    asked_years = set(re.findall(r"\b20\d\d\b", question))
    matches: dict[str, tuple[str | None, str]] = {}
    for chunk in chunks:
        heading = _HEADING.search(chunk.get("content", ""))
        if heading and (not asked_years or heading.group(1) in asked_years):
            matches[chunk["source_path"]] = (heading.group(1), chunk["content"][heading.end() :])
    if len(matches) != 1:
        return None
    ((source, (year, body)),) = matches.items()
    which = f"{year} federal tax return" if year else "federal tax return"
    line = _total_asked(question)
    if line:
        printed = re.search(rf"^{re.escape(line)}: (\$[\d,.]+)$", body, re.MULTILINE)
        name = line if "AGI" in line else line.lower()
        return (which, f"{name} of {printed.group(1)}", source) if printed else None
    refund = re.search(r"^Tax refund amount[^:\n]*: (\$[\d,.]*[1-9][\d,.]*)$", body, re.MULTILINE)
    if refund:
        return which, f"a refund of {refund.group(1)}", source
    owed = re.search(rf"^{_OWED}: (\$[\d,.]*[1-9][\d,.]*)$", body, re.MULTILINE)
    if owed:
        return which, f"{owed.group(1)} owed", source
    return None
