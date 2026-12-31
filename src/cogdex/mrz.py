"""Decoding of the passport machine-readable zone (MRZ).

OCR handles a passport bio-data page badly: the Hindi and English labels sit in
two interleaved columns, so "Passport No." can come out beside the country code
while the number itself lands under "Surname". The MRZ across the foot of the page
is printed in OCR-B expressly to be machine-read and every field carries a check
digit, so it is decoded here and the verified fields are prepended to the page as
clean labelled text.

Only TD3 (the two-line, 44-character passport layout) is handled. ID-card layouts
TD1 and TD2 are not.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from itertools import pairwise

from cogdex import cards

LINE_LENGTH = 44
_LINE = re.compile(r"^[A-Z0-9<]{44}$")
# A scan often loses or adds some of the "<" filler that ends each line. Everything
# worth reading is in the first 28 characters of the second.
# Germany's code is "D<<".
_NAME_LINE = re.compile(r"^P[A-Z<][A-Z][A-Z<]{2}[A-Z0-9<]{20,45}$")
_LOOSE_LINE = re.compile(r"^[A-Z0-9<]{28,48}$")

# Two-digit years are ambiguous. A birth year cannot be in the future, and
# passports are not issued with expiry dates a lifetime away, so the split at 70
# follows the usual ICAO reading.
EXPIRY_PIVOT = 70


@dataclass(frozen=True)
class Passport:
    number: str
    surname: str
    given_names: str
    nationality: str
    sex: str | None
    birth_date: date | None
    expiry_date: date | None


def _char_value(char: str) -> int | None:
    if char == "<":
        return 0
    if char.isdigit():
        return int(char)
    if "A" <= char <= "Z":
        return ord(char) - ord("A") + 10
    return None


def _check_digit(field: str) -> int | None:
    weights = (7, 3, 1)
    total = 0
    for index, char in enumerate(field):
        value = _char_value(char)
        if value is None:
            return None
        total += value * weights[index % 3]
    return total % 10


def _verified(field: str, expected: str) -> bool:
    digit = _check_digit(field)
    return digit is not None and expected.isdigit() and digit == int(expected)


def _to_date(yymmdd: str, *, is_birth: bool, today: date) -> date | None:
    if not yymmdd.isdigit():
        return None
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:])
    if is_birth:
        century = 1900 if yy > today.year % 100 else 2000
    else:
        century = 2000 if yy < EXPIRY_PIVOT else 1900
    try:
        return date(century + yy, mm, dd)
    except ValueError:
        return None


def _clean_name(part: str) -> str:
    return " ".join(part.replace("<", " ").split())


def _split_names(line: str) -> tuple[str, str]:
    surname, _, given = line[5:].partition("<<")
    return _clean_name(surname), _clean_name(given)


def _candidate_lines(text: str) -> list[tuple[str, str]]:
    """Consecutive pairs of MRZ-shaped lines."""
    # A scan can take the leading "P" for a rouble sign, and "<" for a quotation mark.
    lines = [re.sub(r"^\u20bd(?=<)", "P", line.replace(" ", "").replace("\u00ab", "<")).upper() for line in text.splitlines()]
    lines = [line for line in lines if line]
    return [
        (first, second)
        for first, second in pairwise(lines)
        if (_LINE.match(first) and _LINE.match(second) and first.startswith("P"))
        or (_NAME_LINE.match(first) and "<<" in first and _LOOSE_LINE.match(second))
    ]


def _with_lost_first_letter(second: str, text: str) -> str:
    """Put back a first letter OCR dropped, if the page prints the number in full.

    Used only when all three check digits then pass, and only one letter fits.
    """
    if _verified(second[0:9], second[9]):
        return second
    printed = re.findall(r"(?<![A-Z0-9])[A-Z][A-Z0-9]{6,8}(?![A-Z0-9])", text.upper())
    repaired = {
        number[0] + second for number in printed if second.startswith(number[1:])
    }
    whole = [
        line
        for line in repaired
        if _verified(line[0:9], line[9])
        and _verified(line[13:19], line[19])
        and _verified(line[21:27], line[27])
    ]
    return whole[0] if len(whole) == 1 else second


def parse(text: str, today: date | None = None) -> Passport | None:
    """Decode the first verifiable passport MRZ in ``text``.

    Returns None when no MRZ is present or its passport number fails its check
    digit, since a misread number is worse than no answer at all.
    """
    now = today or datetime.now().astimezone().date()

    for first, second in _candidate_lines(text):
        second = _with_lost_first_letter(second, text)
        number_field = second[0:9]
        if not _verified(number_field, second[9]):
            continue

        if second[20:21].isdigit() and _verified(second[13:19], second[19]) and _verified(second[20:26], second[26]):
            # The scan lost the letter for the sex, so all after it moved up by one.
            second = f"{second[:20]}<{second[20:]}"
        birth_field, expiry_field = second[13:19], second[21:27]
        # On a line of the wrong length, a character may be missing from the middle.
        # The birth date's own check digit shows that nothing has shifted.
        if len(second) != LINE_LENGTH and not _verified(birth_field, second[19]):
            continue
        surname, given_names = _split_names(first)
        sex = second[20] if second[20] in {"M", "F"} else None

        return Passport(
            number=number_field.replace("<", ""),
            surname=surname,
            given_names=given_names,
            nationality=second[10:13].replace("<", ""),
            sex=sex,
            birth_date=(
                _to_date(birth_field, is_birth=True, today=now)
                if _verified(birth_field, second[19])
                else None
            ),
            expiry_date=(
                _to_date(expiry_field, is_birth=False, today=now)
                if _verified(expiry_field, second[27])
                else None
            ),
        )
    return None


def summary_block(passport: Passport) -> str:
    holder = " ".join(part for part in (passport.given_names, passport.surname) if part)
    rows = [
        ("Full name", holder),
        ("Surname", passport.surname),
        ("Given names", passport.given_names),
        ("Passport number", passport.number),
        ("Nationality", passport.nationality),
        ("Sex", passport.sex),
        # ISO form so no day/month ambiguity survives into the prompt.
        ("Date of birth", passport.birth_date.isoformat() if passport.birth_date else None),
        ("Date of expiry", passport.expiry_date.isoformat() if passport.expiry_date else None),
    ]
    lines = [f"{label}: {value}" for label, value in rows if value]
    return (
        "PASSPORT DETAILS (decoded from the machine-readable zone, check digits verified):\n"
        + "\n".join(lines)
    )


def prepend_summary(text: str, today: date | None = None) -> str:
    """Put verified passport fields at the top of the page text, if present.

    Leading position matters: it keeps the clean fields in the first chunk, where
    they are retrieved together rather than split from the label they belong to.
    """
    passport = parse(text, today)
    if passport is None:
        card = cards.details(text)
        return f"{card}\n\n{text}" if card else text
    extras = cards.passport_extras(text, passport.birth_date, passport.expiry_date)
    block = "\n".join([summary_block(passport), *(f"{label}: {value}" for label, value in extras)])
    return f"{block}\n\n{text}"
