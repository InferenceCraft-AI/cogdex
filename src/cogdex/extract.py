"""Pull labelled fields from a passport or card so a person can confirm them.

Nothing here writes to Memory. A garbled OCR read stays in the document chunks
until the user saves a corrected value as a fact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from cogdex import insurance, mrz, printed, travel
from cogdex.expiry import _display_name, _kind, expiry_date, policy_end_date

KIND_LABELS = {
    "passport": "Passport",
    "health": "Health insurance",
    "dental": "Dental insurance",
    "vision": "Vision insurance",
    "car": "Car insurance",
    "home": "Home insurance",
    "renters": "Renters insurance",
    "life": "Life insurance",
    "visa": "Visa",
    "licence": "Driver's licence",
    "approval": "Approval notice",
}

_DOC_WORDS = re.compile(
    r"\b(?:passport|visa|licence|license|insurance|card|health|dental|vision|"
    r"auto|car|home|homeowners?|renters?|life|aetna|cigna|approval|notice|i-?797|"
    r"tourist|student|scan|scanned|photo|copy|"
    r"declarations?|policy|driver'?s?|h-?1b|h-?4|f-?1)\b",
    re.IGNORECASE,
)

_MEMBER = re.compile(
    r"(?:member\s*(?:id|number|#)|subscriber\s*id)\s*[:#]?\s*"
    r"([A-Z0-9][A-Z0-9\- ]{2,22}?)"
    r"(?=\s*(?:group|grp|plan|payer|subscriber|policy|insur|\n|$))",
    re.IGNORECASE,
)
# Not "RXGROUP" or "Rx Group", which is the pharmacy's, nor "Group name".
_GROUP = re.compile(
    r"(?<!rx )(?<!rx-)\b(?:group|grp)\s*(?:number|no|#)?\s*[:#]?\s*"
    r"((?=[A-Z-]*\d)[A-Z0-9](?:[A-Z0-9]|-(?=[A-Z0-9])){1,23})\b",
    re.IGNORECASE,
)
_POLICY_LABEL = re.compile(r"\bpolicy\s*(?:number|no\b\.?|#)\s*[:#]?", re.IGNORECASE)
_POLICY_TOKEN = re.compile(r"(?<![A-Z0-9-])[A-Z0-9][A-Z0-9\-]{3,19}(?![A-Z0-9-])", re.IGNORECASE)
_VIN = re.compile(r"[A-HJ-NPR-Z0-9]{17}", re.IGNORECASE)
_PHONE = re.compile(r"(?:1-)?(?:\d{3}-)?\d{3}-\d{4}")
_DATE = re.compile(r"\d{1,2}-\d{1,2}-\d{2,4}|\d{4}-\d{2}-\d{2}|(?:19|20)\d{2}")
# A number printed under one of these labels belongs to that label.
_OTHER_NUMBER = re.compile(
    r"\b(?:agent|agency|code|vin|vehicle|phone|call|claims?|fax|zip|account|loan|"
    r"naic|form|group|member|invoice)\b[^\n\d]*[:#]?\s*$",
    re.IGNORECASE,
)
_NAMED_INSURED = re.compile(
    r"\bnamed\s+insureds?(?:\s*\([^)\n]*\))?[^\S\n]*[:#]?[^\S\n]*\n?[^\S\n]*([^\n]+)",
    re.IGNORECASE,
)
_NAME_LINE = re.compile(r"[A-Z][A-Z.'-]*(?:\s+[A-Z][A-Z.'-]*){1,8}", re.IGNORECASE)
# Headings are set in capitals too. A line with one of these is not a person.
_NOT_A_NAME = re.compile(
    r"\b(?:insur\w*|polic\w*|number|agent|agency|code|date|effective|expir\w*|"
    r"declarations?|page|plan|type|coverages?|limits?|premium|deductible|vehicle|"
    r"auto|car|home\w*|renters?|property|address|company|companies|specialty|"
    r"protection|payments?|medical|liability|period|term|total|street|avenue|road|"
    r"drive|lane|llc|inc|services?|since|status|network|signature|member|subscriber|group|"
    r"benefits?|dependents?|relationship|progressive|geico|allstate|state farm|liberty mutual)\b",
    re.IGNORECASE,
)
# "Member: Maya Rivera", "Subscriber Name MAYA RIVERA", or the name on the next line.
# Not "Member ID", "Member since 2019" or "Member Services".
_CARDHOLDER = re.compile(
    r"^[^\S\n]*(?:(?:primary\s+)?(?:member|subscriber|insured|policy\s?holder|enrollee|cardholder)"
    r"(?:'s)?(?:[^\S\n]+name)?|name|issued\s+to)[^\S\n]*[:#]?[^\S\n]*\n?[^\S\n]*([^\n]+)",
    re.IGNORECASE | re.MULTILINE,
)
_NEXT_FIELD = re.compile(
    r"\s{2,}|\t|[|;]|\s+(?:member|subscriber|id|group|grp|dob|date|plan|rx\w*)\b", re.IGNORECASE
)
# Aetna numbers the people on a card, the subscriber first: "01 MAYA RIVERA".
_NUMBERED_MEMBER = re.compile(r"^[^\S\n]*0[01][^\S\n]+([A-Z][^\n\d]+)$", re.MULTILINE)
# "ID W1234 56789", on a card that never says "member".
_BARE_ID = re.compile(
    r"^[^\S\n]*ID(?:[^\S\n]*(?:no\.?|number|#))?[^\S\n]*:?[^\S\n]*"
    r"((?=[A-Z0-9 -]*\d{4})[A-Z0-9][A-Z0-9 -]{5,18}[A-Z0-9])[^\S\n]*$",
    re.MULTILINE,
)
_GIVEN = re.compile(
    r"given\s+names?\s*[:\n]\s*([A-Z][A-Z \-]{1,40})",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ExtractedField:
    predicate: str
    object: str


@dataclass(frozen=True)
class Extraction:
    path: str
    kind: str
    subject: str
    fields: tuple[ExtractedField, ...]

    @property
    def kind_label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind.replace("_", " ").title())


def title_name(value: str) -> str:
    return " ".join(part.capitalize() for part in value.split() if part)


def _subject_from_path(path: str) -> str:
    name = _DOC_WORDS.sub(" ", _display_name(path))
    # "4417 Renters Insurance" is a scan number, not a person.
    name = re.sub(r"\b\d+\b", " ", name)
    return title_name(re.sub(r"\s+", " ", name).strip(" -_"))


def _field(predicate: str, value: str | None) -> ExtractedField | None:
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", value).strip(" :-#")
    if not cleaned:
        return None
    return ExtractedField(predicate, cleaned)


def _passport_fields(passport: mrz.Passport) -> tuple[str, list[ExtractedField]]:
    holder = " ".join(part for part in (passport.given_names, passport.surname) if part)
    subject = title_name(holder) if holder else ""
    found = [
        _field("full name", subject),
        _field("passport number", passport.number),
        _field("nationality", passport.nationality),
        _field("sex", passport.sex),
        _field("date of birth", passport.birth_date.isoformat() if passport.birth_date else None),
        _field(
            "date of expiry",
            passport.expiry_date.isoformat() if passport.expiry_date else None,
        ),
    ]
    return subject, [field for field in found if field]


def _is_policy_id(token: str) -> bool:
    if not re.search(r"\d", token):
        return False
    return not any(shape.fullmatch(token) for shape in (_VIN, _PHONE, _DATE))


def _policy_number(text: str) -> str | None:
    """The policy number, or None when the page does not make clear which it is.

    A blank is easy to fill in while confirming. A wrong number looks right.
    """
    labels = list(_POLICY_LABEL.finditer(text))
    for label in labels:
        # "RWC 4182077": the letters belong to it.
        spaced = re.match(r"[^\S\n]*([A-Z]{2,5} \d{5,12})(?![\w-])", text[label.end() :])
        if spaced:
            return spaced[1]
        beside = _POLICY_TOKEN.match(text[label.end() :].lstrip())
        if beside and _is_policy_id(beside[0]):
            return beside[0]

    # Declarations pages often print the labels in one column and the values
    # later, so the word after "Policy Number:" is the next label.
    found: set[str] = set()
    for label in labels:
        for token in _POLICY_TOKEN.finditer(text, label.end(), label.end() + 800):
            # Away from its label, "RAV4" or "F-150" is the car.
            if len(token[0]) >= 6 and _is_policy_id(token[0]) and not _OTHER_NUMBER.search(text[: token.start()][-60:]):
                found.add(token[0])
    lettered = {token for token in found if re.search(r"[A-Za-z]", token)}
    for group in (lettered, found):
        if len(group) == 1:
            return group.pop()
    return None


def _person_name(line: str) -> str | None:
    value = line.strip(" :,")
    if not _NAME_LINE.fullmatch(value) or _NOT_A_NAME.search(value):
        return None
    return " ".join("and" if p.lower() == "and" else p.capitalize() for p in value.split())


def _named_insured(text: str, policy: str | None) -> str | None:
    """The people on the policy, when the page actually names them."""
    for named in _NAMED_INSURED.finditer(text):
        person = _person_name(named[1])
        if person:
            return person
    if policy:
        # Column layout: the name is the line printed after the number.
        after = text[text.index(policy) + len(policy) :].strip().splitlines()
        if after:
            return _person_name(after[0])
    return None


def _cardholder(text: str) -> str | None:
    """The person a card is issued to. The first, when it lists a family."""
    for pattern in (_CARDHOLDER, _NUMBERED_MEMBER):
        for found in pattern.finditer(text):
            value = _NEXT_FIELD.split(found[1].strip())[0]
            # "RIVERA, MAYA ELENA"
            last_first = re.fullmatch(r"([^,]+),\s*([^,]+)", value)
            person = _person_name(f"{last_first[2]} {last_first[1]}" if last_first else value)
            if person:
                return person
    return None


def _insurance_fields(text: str, kind: str) -> tuple[str | None, list[ExtractedField]]:
    member = _MEMBER.search(text)
    if member is None and kind in ("health", "dental", "vision"):
        member = _BARE_ID.search(text)
    group = _GROUP.search(text)
    policy = _policy_number(text)
    found = [
        _field("member id", member[1] if member else None),
        _field("group number", group[1] if group else None),
        _field("policy number", policy),
    ]
    subject = _named_insured(text, policy) or _cardholder(text)
    return subject, [field for field in found if field]


def _card_kind(path: str, text: str) -> str | None:
    label = _kind(Path(path).name, text)
    return {
        "Passport": "passport",
        "Visa": "visa",
        "Driver's licence": "licence",
        "Approval notice (I-797)": "approval",
    }.get(label)


def extract(path: str, text: str) -> Extraction | None:
    """Structured fields from ``text``, or None when there is nothing to confirm."""
    if travel.is_travel_history(text):
        return None

    subject = _subject_from_path(path)
    kind: str | None = None
    fields: list[ExtractedField] = []

    passport = mrz.parse(text)
    if passport is not None:
        kind = "passport"
        named, fields = _passport_fields(passport)
        if passport.expiry_date is None:
            # Its check digit failed. Offer the printed date to be confirmed.
            on_page = expiry_date(text)
            expires = _field("date of expiry", on_page.isoformat() if on_page else None)
            if expires:
                fields.append(expires)
        if named:
            subject = named
    else:
        insurance_kind = insurance.classify(text)
        if insurance_kind:
            if insurance_kind == "home" and insurance.is_renters(text):
                insurance_kind = "renters"
            kind = insurance_kind
            named, fields = _insurance_fields(text, insurance_kind)
            if named:
                subject = named
            if fields:
                ends = policy_end_date(text)
                end_field = _field("policy ends", ends.isoformat() if ends else None)
                if end_field:
                    fields.append(end_field)
                kind_field = _field("insurance kind", KIND_LABELS[insurance_kind])
                if kind_field:
                    fields.append(kind_field)
        else:
            kind = _card_kind(path, text)
            if kind:
                when = expiry_date(text)
                named = printed.holder(kind, text)
                for predicate, value in printed.details(kind, text, when):
                    detail = _field(predicate, value)
                    if detail:
                        fields.append(detail)
                given = _GIVEN.search(text)
                if named:
                    subject = named
                elif given:
                    given_name = title_name(given[1])
                    if not subject:
                        subject = given_name
                    fields.insert(0, ExtractedField("given names", given_name))
                expiry = _field("date of expiry", when.isoformat() if when else None)
                if expiry:
                    fields.append(expiry)
                # A name or birth date alone is no sign of an ID: a vaccination record
                # and a card statement print those too.
                if not any(f.predicate.endswith(("number", "expiry")) for f in fields):
                    return None

    fields = [field for field in fields if field.object]
    if not kind or not fields:
        return None
    return Extraction(path=path, kind=kind, subject=subject, fields=tuple(fields))
