from datetime import date

from cogdex.extract import extract
from cogdex.mrz import parse

TODAY = date(2026, 8, 2)
LINE1 = "P<INDMARLOW<<KEVIN<<<<<<<<<<<<<<<<<<<<<<<<<<"
LINE2 = "N1234567<7IND9203181F31061101234567890123<36"
MRZ = f"{LINE1}\n{LINE2}"

AETNA = """
Aetna
Member ID W4815 16234
Group Number 445566
Subscriber DYLAN HAYES
"""

VISA = "Given Name\nKEVIN\n18MAR 1992\nExpiration Date\n14OCT2028\nVisa Type /Class"


def test_passport_fields_come_from_the_mrz() -> None:
    found = extract("/docs/Kevin_Passport.pdf", MRZ)
    assert found is not None
    assert found.kind == "passport"
    assert found.subject == "Kevin Marlow"
    values = {field.predicate: field.object for field in found.fields}
    assert values["passport number"] == "N1234567"
    assert values["date of birth"] == "1992-03-18"
    assert values["date of expiry"] == "2031-06-11"
    assert values["nationality"] == "IND"


def test_bad_mrz_does_not_invent_a_review() -> None:
    corrupted = f"{LINE1}\n{'N1234568<7' + LINE2[10:]}"
    assert parse(corrupted, TODAY) is None
    assert extract("/docs/Kevin_Passport.pdf", corrupted) is None


def test_insurance_card_fields() -> None:
    found = extract("/docs/Dylan_Aetna.pdf", AETNA)
    assert found is not None
    assert found.kind == "health"
    assert found.subject == "Dylan Hayes"
    values = {field.predicate: field.object for field in found.fields}
    assert values["member id"] == "W4815 16234"
    assert values["group number"] == "445566"
    assert values["insurance kind"] == "Health insurance"


def test_visa_keeps_the_expiry_for_confirmation() -> None:
    found = extract("/docs/Kevin_H4_Visa.pdf", VISA)
    assert found is not None
    assert found.kind == "visa"
    values = {field.predicate: field.object for field in found.fields}
    assert values["date of expiry"] == "2028-10-14"
    assert values["given names"] == "Kevin"


def test_plain_notes_are_not_queued() -> None:
    assert extract("/docs/note.txt", "place of issue is Houston") is None


def test_travel_history_is_skipped() -> None:
    text = (
        "View Travel History\nTravel History Results\n2024-04-17\nArrival\nATL\n"
        "OMB No. 1651-0111 Expiration Date: 07/31/2025"
    )
    assert extract("/docs/I94.pdf", text) is None
