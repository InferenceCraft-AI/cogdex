"""Read the fields of an ID card and put them, labelled, above the page's text.

Licences around the world number their fields instead of naming them: 4b is the end
date in Texas and in Germany, 5 is the number in Europe and 4d in America. Others name
them in Spanish. Cogdex knew neither, so it said it could not find a licence that was
right there. A field is written only when one value fits it.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from cogdex.dates import _MONTHS, _build, date_order

DETAILS = "DETAILS (read from the fields on the card):"

_LICENCE = re.compile(
    r"\bdriv(?:er['\u2019]?s?|ing)\s+licen[cs]e\b|\bf[üu]hrerschein\b|\bpermis\s+de\s+conduire\b|"
    r"\blicencia\s+(?:para|de)\s+(?:conducir|manejar)\b|\bcarteira\s+nacional\s+de\s+habilita",
    re.IGNORECASE,
)
_SSN_CARD = re.compile(r"\bsocial\s+security\b[\s\S]*\bestablished\s+for\b", re.IGNORECASE)
_MEDICARE = re.compile(r"\bmedicare\s+health\s+insurance\b", re.IGNORECASE)
_GREEN_CARD = re.compile(r"\bunited\s+states\s+of\s+america\b[\s\S]{0,40}\bpermanent\s+resident\b", re.IGNORECASE)
_WORK_PERMIT = re.compile(r"\bemployment\s+authorization(?:\s+card)?\s*$", re.IGNORECASE | re.MULTILINE)
_PRESCRIPTION = re.compile(r"^\s*(?:rx|prescription)\s*(?:#|no\b\.?|number)\s*:?\s*([A-Z]?\d[\d-]{4,14})\b", re.IGNORECASE | re.MULTILINE)
# A card holds little text. A lease that mentions a driver's licence is not one.
_LONGEST_CARD = 1600

_TITLES = re.compile(r"^(?:MR|MRS|MS|MISS|DR)\.?\s+", re.IGNORECASE)
_NAME = re.compile(r"[^\W\d_][^\W\d_'\u2019.-]*(?: [^\W\d_][^\W\d_'\u2019.-]*){0,5}")
_NOT_NAMES = re.compile(
    r"\b(?:none|class|sex|eyes|hair|date|name|nombre|licen[cs]e|licencia|address|number|usa|states?|"
    r"specimen|signature|donor|restrictions?|endorsements?)\b",
    re.IGNORECASE,
)

_DAY_MONTH_YEAR = re.compile(r"\b(\d{1,2})[ .-]?([A-Z]{3,9})\.?\s*(?:/\s*[^\W\d_]+\.?\s*)?[ .-]?(\d{4}|\d{2})\b", re.IGNORECASE)
_NUMBERS = re.compile(r"(?<!\d)(\d{1,2})([/. -])\s?(\d{1,2})\2\s?(\d{4}|\d{2})(?!\d)")
_YEAR_FIRST = re.compile(r"(?<!\d)((?:19|20)\d{2})([/. -])(\d{1,2})\2(\d{1,2})(?!\d)")


def _today() -> date:
    return datetime.now().astimezone().date()


def _year(value: str, past: bool) -> int:
    if len(value) == 4:
        return int(value)
    year = 2000 + int(value)
    return year - 100 if past and year > _today().year else year


def read_date(value: str, order: str, *, past: bool) -> date | None:
    """The first date in ``value``: "08 FEB /FÉV 22", "06 10 2020", "2028/08/14"."""
    found = _YEAR_FIRST.search(value)
    if found:
        return _build(int(found[1]), int(found[3]), int(found[4]))
    found = _DAY_MONTH_YEAR.search(value)
    if found and found[2][:3].lower() in _MONTHS:
        return _build(_year(found[3], past), _MONTHS[found[2][:3].lower()], int(found[1]))
    found = _NUMBERS.search(value)
    if not found:
        return None
    first, second, year = int(found[1]), int(found[3]), _year(found[4], past)
    # Only day-first countries put dots or spaces between the numbers.
    month_first = order == "mdy" and found[2] in "/-"
    pairs = [(first, second), (second, first)] if month_first else [(second, first), (first, second)]
    return next((when for month, day in pairs if (when := _build(year, month, day))), None)


def _after(label: str, text: str, flags: int = re.IGNORECASE) -> list[str]:
    """What follows ``label`` on its line, or the line under it when nothing does."""
    found = []
    for at in re.finditer(rf"^[^\S\n]*(?:{label})[^\S\n]*[:.]?(?P<rest>[^\n]*)(?:\n(?P<next>[^\n]*))?", text, flags | re.MULTILINE):
        rest = at["rest"].strip(" :.|")
        found.append(rest or (at["next"] or "").strip())
    return [value for value in found if value]


def _one(values: list) -> object | None:
    found = list(dict.fromkeys(value for value in values if value))
    return found[0] if len(found) == 1 else None


def _person(value: str) -> str | None:
    value = _TITLES.sub("", value.strip(" ,"))
    return value if _NAME.fullmatch(value) and len(value) > 1 and not _NOT_NAMES.search(value) else None


def _number(value: str) -> str | None:
    """"KA05 20140071826" or "M0417 - 22609 - 05814", when that is all there is."""
    value = value.strip()
    parts = re.split(r"\s+(?:-\s+)?", value)
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9 -]{4,24}", value) or sum(c.isdigit() for c in value) < 4:
        return None
    # A word with no digit in it belongs to the next field.
    return value if all(re.search(r"\d", part) for part in parts) else None


def _tidy(name: str) -> str:
    return " ".join(part.capitalize() if part.isupper() else part for part in name.split())


def _licence_name(text: str) -> str | None:
    both = _one(_after(r"1\s*[,/]\s*2\.?\s*(?:name\S*)?", text))
    if both and str(both).count(",") == 1:
        last, first = (part.strip() for part in str(both).split(","))
        if _person(last) and _person(first):
            return f"{first} {last}"
    last = _one([_person(v) for v in _after(r"1\.?(?=\s+[^\W\d_])|LN\b", text)])
    first = _one([_person(v) for v in _after(r"2\.?(?=\s+[^\W\d_])|FN\b", text)])
    if last and first:
        return f"{first} {last}"
    named = _one([_person(v) for v in _after(r"(?:full\s+)?name|nombre(?:\s*\(s\))?|nome", text)])
    if named and " " in str(named):
        return str(named)
    # New York: the surname, then "ROWAN, PATRICK", then the address.
    for found in re.finditer(r"^([A-Z][A-Z' -]+)\n([A-Z][A-Z'-]+), ?([A-Z][A-Z' ]*)\n\d+ ", text, re.MULTILINE):
        if _person(found[1]) and _person(found[2]):
            return f"{found[2]} {found[3]} {found[1]}"
    # New South Wales: "Imogen Clare DRUMMOND".
    shaped = re.findall(r"^((?:[A-Z][a-z]+ ){1,3}[A-Z][A-Z'-]{2,})$", text, re.MULTILINE)
    return shaped[0] if len(shaped) == 1 and _person(shaped[0]) else None


def _dates(label: str, text: str, order: str, *, past: bool) -> date | None:
    found = _one([read_date(value, order, past=past) for value in _after(label, text)])
    return found if isinstance(found, date) else None


def _inline_date(label: str, text: str, order: str, *, past: bool) -> date | None:
    """A date beside its label anywhere on a line: "SEX F  DOB 08/21/1991"."""
    values = [read_date(m[1], order, past=past) for m in re.finditer(rf"\b(?:{label})[^\S\n]*:?[^\S\n]+([\d/. -]{{8,12}})", text)]
    found = _one(values)
    return found if isinstance(found, date) else None


def _british(number: str) -> str:
    """In "ABERN803275CI9KT" the two after the digits are initials, or 9 for none."""
    if not re.fullmatch(r"[A-Z9]{5}\d{6}[A-Z0-9]{3}[A-Z]{2}", number):
        return number
    return number[:11] + number[11:13].replace("1", "I").replace("0", "O") + number[13:]


def _licence(text: str) -> list[tuple[str, object]]:
    order = date_order(text)
    number = _one([_number(v) for v in _after(r"4d\.?\s*(?:(?:DLN?|LIC|ID|NUMBER\S*|NO\.?|#)\s*)*", text)])
    number = number or _one([
        _number(v)
        for v in _after(
            r"(?:DLN?\b|(?:driver['\u2019]?s?\s+)?licen[cs]e|licencia)\s*(?:number|no\b\.?|#)?"
            r"|(?:no\b\.?|n[úu]mero)\s+de\s+licencia", text)
    ])
    # "5." is the number in Europe. In America it is the card's own control number.
    number = number or _one([_number(v) for v in _after(r"5\.(?=\s)", text)])
    number = number or _one([_number(v) for v in _after(r"ID(?:\s*(?:number|no\b\.?|#))?", text)])
    born = _dates(r"3\.?\s*(?:DOB\S*|date of birth)?(?=\s|$)", text, order, past=True)
    born = born or _dates(r"date\s+of\s+birth|birth\s*date|DOB\S*|fecha\s+de\s+nacimiento", text, order, past=True)
    born = born or _inline_date("DOB", text, order, past=True)
    ends = _dates(r"4b\.?\s*(?:exp\S*)?", text, order, past=False)
    ends = ends or _dates(
        r"exp(?:ires|iry|iration)?(?:\s+date)?|date\s+of\s+expiry|valid(?:ity)?\s*(?:till|until|to|\(\w+\))|"
        r"vencimiento|vigencia|v[áa]lida?\s+hasta|vence|g[üu]ltig\s+bis", text, order, past=False)
    issued = _dates(r"4a\.?\s*(?:iss\S*)?", text, order, past=True)
    issued = issued or _dates(r"iss(?:ued?)?(?:\s+date)?|date\s+of\s+issue|expedici[óo]n|fecha\s+de\s+expedici[óo]n", text, order, past=True)
    issued = issued or _inline_date("ISS", text, order, past=True)
    if ends and ((born and ends <= born) or (issued and ends <= issued)):
        ends = None
    return [
        ("Full name", _licence_name(text)), ("Licence number", _british(number) if number else None), ("Date of birth", born),
        ("Date of issue", issued if issued and (not born or issued > born) else None), ("Date of expiry", ends),
    ]


def _full_name(text: str) -> str | None:
    last = _one([_person(v) for v in _after(r"(?:last\s+|sur)name", text)])
    first = _one([_person(v) for v in _after(r"given\s+names?|first\s+name", text)])
    return f"{first} {last}" if first and last else None


def _uscis(text: str) -> list[tuple[str, object]]:
    ends = _dates(r"card\s+expires", text, "mdy", past=False)
    if not ends:
        # Its label is small and often lost. Only one date on the card lies ahead.
        dates = [read_date(line, "mdy", past=False) for line in text.splitlines()]
        ends = _one([when for when in dates if when and _today() < when and when.year < _today().year + 12])
    card = _one([v for v in _after(r"card\s*#", text) if re.fullmatch(r"[A-Z]{3}\d{10}", v)])
    return [
        ("Full name", _full_name(text)),
        ("USCIS number", _one([v for v in _after(r"uscis\s*#", text) if re.fullmatch(r"\d{3}-?\d{3}-?\d{3}", v)])),
        ("Category", _one([v for v in _after(r"category", text) if re.fullmatch(r"[A-Z]{1,3}\d{1,2}[A-Z]?", v)])),
        ("Card number", card),
        ("Country of birth", _one([_person(v) for v in _after(r"country\s+of\s+birth", text)])),
        ("Date of birth", _dates(r"date\s+of\s+birth", text, "mdy", past=True)),
        ("Valid from", _dates(r"valid\s+from|resident\s+since", text, "mdy", past=True)),
        ("Date of expiry", ends),
    ]


def _block(title: str, rows: list[tuple[str, object]]) -> str | None:
    lines = [
        f"{label}: {value.isoformat() if isinstance(value, date) else _tidy(str(value)) if label == 'Full name' else value}"
        for label, value in rows
        if value
    ]
    # A name alone tells nobody anything the page did not.
    return "\n".join([f"{title} {DETAILS}", *lines]) if len(lines) > 1 else None


def details(text: str) -> str | None:
    """The labelled fields of the card in ``text``, or None if it is not one we know."""
    if len(text) > _LONGEST_CARD:
        return None
    if _GREEN_CARD.search(text):
        return _block("GREEN CARD (permanent resident card)", _uscis(text))
    if _WORK_PERMIT.search(text):
        return _block("WORK PERMIT (employment authorization card, EAD)", _uscis(text))
    if _SSN_CARD.search(text):
        return _block("SOCIAL SECURITY CARD", [
            ("Full name", _one([_person(v) for v in re.findall(r"established\s+for\s*\n([^\n]+)", text, re.IGNORECASE)])),
            ("Social Security number", _one(re.findall(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)", text))),
        ])
    if _MEDICARE.search(text):
        return _block("MEDICARE CARD", [
            ("Full name", _one([_person(v) for v in _after(r"name(?:/nombre)?", text)])),
            ("Medicare number", _one(re.findall(r"\b\d[A-Z][A-Z0-9]\d-?[A-Z][A-Z0-9]\d-?[A-Z]{2}\d{2}\b", text))),
        ])
    if _LICENCE.search(text[:400]):
        return _block("DRIVER'S LICENCE", _licence(text))
    number = _PRESCRIPTION.findall(text)
    if len(set(number)) == 1:
        return f"PRESCRIPTION DETAILS:\nPrescription number (Rx #): {number[0]}"
    return None


def passport_extras(text: str, born: date | None, ends: date | None) -> list[tuple[str, str]]:
    """The issue date and birthplace, which a passport's coded lines leave out."""
    order = date_order(text)
    lines = text.splitlines()
    rows: list[tuple[str, str]] = []

    def under(label: str) -> list[str]:
        return [
            lines[at + 1].strip() for at, line in enumerate(lines[:-1]) if re.search(label, line, re.IGNORECASE)
        ]

    def fits(when: date | None) -> bool:
        return bool(when and ends and when < ends and when <= _today() and when != born and (not born or when > born))

    issued = _one([w for v in under(r"date\s+of\s+issue\b") if fits(w := read_date(v, order, past=True))])
    if not issued:
        # Three dates are printed: birth, issue and expiry. The other two are known.
        issued = _one([w for line in lines if fits(w := read_date(line, order, past=True))])
    if isinstance(issued, date):
        rows.append(("Date of issue", issued.isoformat()))
    places = [
        v for v in under(r"place\s+of\s+birth\b")
        if re.fullmatch(r"[^\W\d_][^\d<:]{2,40}", v)
        and not re.search(r"/|\b(?:date|place|issue|expiry|sex|authority|passport|name|specimen)\b", v, re.IGNORECASE)
    ]
    place = _one(places)
    if place:
        rows.append(("Place of birth", str(place)))
    return rows


# On a North American car since 1981 the ninth character checks the other sixteen, so
# a number read correctly always passes. A European one has no check and is left alone.
_VIN = re.compile(r"(?<![A-Z0-9])[A-Z0-9]{17}(?![A-Z0-9])")
_VIN_VALUES = {c: v for v, group in {
    1: "AJ1", 2: "BKS2", 3: "CLT3", 4: "DMU4", 5: "ENV5", 6: "FW6", 7: "GPX7", 8: "HY8", 9: "RZ9", 0: "0",
}.items() for c in group}
_VIN_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
_MISREAD = {"5": "S", "S": "5", "8": "B", "B": "8", "2": "Z", "Z": "2", "6": "G", "G": "6", "O": "0", "Q": "0", "I": "1"}


def _vin_holds(vin: str) -> bool:
    if any(c not in _VIN_VALUES for c in vin):
        return False
    left = sum(_VIN_VALUES[c] * w for c, w in zip(vin, _VIN_WEIGHTS, strict=True)) % 11
    return vin[8] == ("X" if left == 10 else str(left))


def correct_scan(text: str) -> str:
    """Put right a VIN or a USCIS number whose own rules show how it was misread."""

    def vin(found: re.Match[str]) -> str:
        read = found[0]
        if not re.search(r"\d", read) or not re.search(r"[A-Z]", read) or read[0] not in "12345" or _vin_holds(read):
            return read
        # These three are never used in a VIN.
        plain = read.translate(str.maketrans("OQI", "001"))
        if _vin_holds(plain):
            return plain
        fixed = {
            candidate
            for at, char in enumerate(plain)
            if char in _MISREAD and _vin_holds(candidate := plain[:at] + _MISREAD[char] + plain[at + 1 :])
        }
        return fixed.pop() if len(fixed) == 1 else read

    text = _VIN.sub(vin, text)
    return re.sub(r"(?<![A-Z0-9])[I1L][O0]E(?=\d{10}(?!\d))", "IOE", text)
