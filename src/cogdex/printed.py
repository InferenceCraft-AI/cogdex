"""Details printed beside their labels on a passport, visa, licence or I-797.

A passport's coded lines are read in ``mrz``. This is for documents without
them. A value is offered only when its label and its shape agree, and only one
value fits: a blank is easy to fill in, and a wrong number looks right.
"""

from __future__ import annotations

import re
from datetime import date

from cogdex.dates import date_order
from cogdex.expiry import _first_date

# "Surname / Nom", "Given Names / Prénoms"
_TRANSLATED = r"(?:[^\S\n]*/[^\S\n]*[^\W\d_]+)*"


def _name_label(words: str) -> re.Pattern[str]:
    return re.compile(
        rf"^[^\S\n]*(?:{words}){_TRANSLATED}[^\S\n]*(?:\(s\))?(?P<colon>:?)(?P<rest>[^\n]*)(?:\n(?P<next>[^\n]*))?",
        re.IGNORECASE | re.MULTILINE,
    )


_FULL_NAME = _name_label(r"(?:full[^\S\n]+)?name(?:[^\S\n]+of[^\S\n]+holder)?")
# A scan can read "Name" as "Neme" or "Narne".
_SURNAME = _name_label(r"sur(?:n[a-z]me|narne)|last[^\S\n]+name|family[^\S\n]+name")
_GIVEN = _name_label(r"given[^\S\n]+(?:n[a-z]mes?|narnes?)|first[^\S\n]+names?")
_BENEFICIARY = _name_label(r"beneficiary(?:[^\S\n]+A\d{3}[^\S\n]?\d{3}[^\S\n]?\d{3})?")
_NATIONALITY = _name_label(r"nationality")

# Letters, with the marks names use. Capitals only where no colon marks the value.
_WORDS = re.compile(r"[^\W\d_](?:[^\W\d_]|[.'’-])*(?:[^\S\n]+[^\W\d_](?:[^\W\d_]|[.'’-])*){0,6}")
_LABEL_WORDS = re.compile(
    r"\b(?:sur|given|first|last|full|middle)?names?\b|\b(?:given|passport|nationality|sex|gender|"
    r"country|code|type|visa|class|entries|date|birth|place|issue|issued|expir\w*|republic|number|"
    r"no|licen[cs]e|driver|control|annotation|address|petitioner|beneficiary|notice|authority|"
    r"spouse|father|mother|signature|eyes|height|hgt|restrictions?|endorsements?|none)\b",
    re.IGNORECASE,
)

_PASSPORT_NUMBER = re.compile(r"\bpassport[^\S\n]*(?:number|no\b\.?|#)", re.IGNORECASE)
_LICENCE_NUMBER = re.compile(
    r"\b(?:(?:driver'?s?[^\S\n]+)?licen[cs]e[^\S\n]*(?:number|no\b\.?|#)|DLN?\b(?:[^\S\n]*(?:number|no\b\.?|#))?)",
    re.IGNORECASE,
)
_VISA_NUMBER = re.compile(r"\bvisa[^\S\n]*(?:number|no\b\.?|#)", re.IGNORECASE)
_CONTROL_NUMBER = re.compile(r"\bcontrol[^\S\n]*(?:number|no\b\.?|#)", re.IGNORECASE)
_RECEIPT_NUMBER = re.compile(r"\breceipt[^\S\n]*(?:number|no\b\.?|#)", re.IGNORECASE)

_BIRTH = re.compile(r"\b(?:date[^\S\n]+of[^\S\n]+birth|birth[^\S\n]*date|DOB)\b", re.IGNORECASE)
_SEX = re.compile(
    rf"\b(?:sex|gender)\b{_TRANSLATED}[^\S\n]*[:.]?[^\S\n]*\n?[^\S\n]*(M|F|X|male|female)\b(?![^\S\n]*[/.'])",
    re.IGNORECASE,
)

# A licence often prints the name with no label, above the street address.
_NAME_ABOVE_ADDRESS = re.compile(
    r"^(?:1\.?[^\S\n]+)?(?P<surname>[A-Z][A-Z' -]+)\n(?:2\.?[^\S\n]+)?(?P<given>[A-Z][A-Z' -]+)\n"
    r"(?:8\.?[^\S\n]+)?\d+[^\S\n]+(?=[^\n]*[A-Za-z]{2})",
    re.MULTILINE,
)


def _title(value: str) -> str:
    return " ".join(part.capitalize() if part.isupper() else part for part in value.split())


def _words(value: str, capitals: bool) -> str | None:
    # Two spaces separate columns.
    value = re.split(r"\s{2,}|\t|[|;]", value.strip())[0].strip(" :,")
    if not _WORDS.fullmatch(value) or _LABEL_WORDS.search(value):
        return None
    return value if value.isupper() or not capitals else None


def _beside(label: re.Pattern[str], text: str) -> str | None:
    """The words after ``label``, or on the line under it."""
    for found in label.finditer(text):
        rest = found["rest"]
        if rest.strip():
            value = _words(rest, capitals=not found["colon"])
        else:
            value = _words(found["next"] or "", capitals=True)
        if value:
            return value
    return None


def _number(label: re.Pattern[str], shape: str, text: str) -> str | None:
    """The one value of this shape beside or just under ``label``."""
    token = re.compile(rf"(?<![A-Z0-9-])(?:{shape})(?![A-Z0-9-]|/\d)")
    found: set[str] = set()
    for at in label.finditer(text):
        lines = text[at.end() :].split("\n")[:3]
        # The label's own line first, so a neighbour's number is not picked up.
        for line in lines:
            values = token.findall(line)
            if values:
                found.add(values[0])
                break
            if line is not lines[0] and re.search(r"\b(?:number|no)\b", line, re.IGNORECASE):
                break
    return found.pop() if len(found) == 1 else None


def _birth_date(text: str, expires: date | None) -> str | None:
    order = date_order(text)
    found = set()
    for at in _BIRTH.finditer(text):
        # Its own line or the next: further on is another field's date. A visa prints
        # "Birth Date" and "Nationality" side by side, so a scan reads both first.
        lines = text[at.end() :].split("\n")[:3]
        if len(lines) > 1 and re.fullmatch(r"\s*(?:nationality|sex)\s*", lines[1], re.IGNORECASE):
            del lines[1]
        near = "\n".join(lines[:2])
        when = _first_date(near, order)
        if when and when < date.today() and (expires is None or when < expires):
            found.add(when)
    return found.pop().isoformat() if len(found) == 1 else None


def _last_first(value: str) -> str:
    """"MENON, DEV PRAKASH" → "DEV PRAKASH MENON"."""
    parts = [part.strip() for part in value.split(",")]
    return f"{parts[1]} {parts[0]}" if len(parts) == 2 else value


def holder(kind: str, text: str) -> str | None:
    """Whose document it is, in full, or None if the page does not make it clear."""
    if kind == "approval":
        for found in _BENEFICIARY.finditer(text):
            line = found["rest"] if found["rest"].strip() else found["next"] or ""
            value = _words(_last_first(line.strip(" :")), capitals=True)
            if value and " " in value:
                return _title(value)
        return None
    given, surname = _beside(_GIVEN, text), _beside(_SURNAME, text)
    full = _beside(_FULL_NAME, text)
    if full and " " in full:
        return _title(full)
    if given and surname:
        return _title(f"{given} {surname}")
    if kind == "licence":
        for found in _NAME_ABOVE_ADDRESS.finditer(text):
            first, last = _words(found["given"], True), _words(found["surname"], True)
            if first and last:
                return _title(f"{first} {last}")
    return None


def details(kind: str, text: str, expires: date | None) -> list[tuple[str, str | None]]:
    """(name, value) pairs in the order a person would check them."""
    found: list[tuple[str, str | None]] = [("full name", holder(kind, text))]
    if kind == "passport":
        nationality = _beside(_NATIONALITY, text)
        sex = _SEX.search(text)
        found += [
            ("passport number", _number(_PASSPORT_NUMBER, r"(?=[A-Z]*\d{5})[A-Z0-9]{6,10}", text)),
            ("nationality", nationality),
            ("sex", sex[1][0].upper() if sex else None),
        ]
    elif kind == "licence":
        shape = r"(?=(?:[A-Z-]*\d){5})[A-Z0-9][A-Z0-9-]{4,18}[A-Z0-9]"
        found.append(("licence number", _number(_LICENCE_NUMBER, shape, text)))
    elif kind == "visa":
        found += [
            ("visa number", _number(_VISA_NUMBER, r"[A-Z]?\d{7,14}", text)),
            ("visa control number", _number(_CONTROL_NUMBER, r"\d{12,14}", text)),
        ]
    elif kind == "approval":
        found.append(("receipt number", _number(_RECEIPT_NUMBER, r"[A-Z]{3}\d{10}", text)))
    if kind != "approval":
        found.append(("date of birth", _birth_date(text, expires)))
    return found
