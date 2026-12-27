"""Pull labelled fields from a passport or card so a person can confirm them.

Nothing here writes to Memory. A garbled OCR read stays in the document chunks
until the user saves a corrected value as a fact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from cogdex import insurance, mrz, travel
from cogdex.expiry import _display_name, _kind, expiry_date

KIND_LABELS = {
    "passport": "Passport",
    "health": "Health insurance",
    "dental": "Dental insurance",
    "vision": "Vision insurance",
    "car": "Car insurance",
    "home": "Home insurance",
    "life": "Life insurance",
    "visa": "Visa",
    "licence": "Driver's licence",
    "approval": "Approval notice",
}

_DOC_WORDS = re.compile(
    r"\b(?:passport|visa|licence|license|insurance|card|health|dental|vision|"
    r"auto|car|home|life|aetna|cigna|approval|notice|i-?797)\b",
    re.IGNORECASE,
)

_MEMBER = re.compile(
    r"(?:member\s*(?:id|number|#)|subscriber\s*id)\s*[:#]?\s*"
    r"([A-Z0-9][A-Z0-9\- ]{2,22}?)"
    r"(?=\s*(?:group|grp|plan|payer|subscriber|policy|insur|\n|$))",
    re.IGNORECASE,
)
_GROUP = re.compile(
    r"(?:group|grp)\s*(?:number|no|#)?\s*[:#]?\s*([A-Z0-9]{2,12})\b",
    re.IGNORECASE,
)
_POLICY = re.compile(
    r"policy\s*(?:number|no|#)\s*[:#]?\s*([A-Z0-9\-]{4,20})\b",
    re.IGNORECASE,
)
_SUBSCRIBER = re.compile(
    r"subscriber(?:\s*name)?\s*[:#]?\s*([A-Z][A-Za-z .'-]{1,40})",
    re.IGNORECASE,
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
    name = re.sub(r"\s+", " ", name).strip(" -_")
    return title_name(name) if name else Path(path).stem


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


def _insurance_fields(text: str) -> tuple[str | None, list[ExtractedField]]:
    member = _MEMBER.search(text)
    group = _GROUP.search(text)
    policy = _POLICY.search(text)
    subscriber = _SUBSCRIBER.search(text)
    found = [
        _field("member id", member[1] if member else None),
        _field("group number", group[1] if group else None),
        _field("policy number", policy[1] if policy else None),
    ]
    subject = title_name(subscriber[1]) if subscriber else None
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
        if named:
            subject = named
    else:
        insurance_kind = insurance.classify(text)
        if insurance_kind:
            kind = insurance_kind
            named, fields = _insurance_fields(text)
            if named:
                subject = named
            if fields:
                kind_field = _field("insurance kind", KIND_LABELS[insurance_kind])
                if kind_field:
                    fields.append(kind_field)
        else:
            kind = _card_kind(path, text)
            if kind:
                given = _GIVEN.search(text)
                if given:
                    given_name = title_name(given[1])
                    if not subject:
                        subject = given_name
                    fields.append(ExtractedField("given names", given_name))
                when = expiry_date(text)
                expiry = _field("date of expiry", when.isoformat() if when else None)
                if expiry:
                    fields.append(expiry)

    fields = [field for field in fields if field.object]
    if not kind or not fields:
        return None
    if not subject:
        subject = _subject_from_path(path) or Path(path).stem
    return Extraction(path=path, kind=kind, subject=subject, fields=tuple(fields))
