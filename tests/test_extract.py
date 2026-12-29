from datetime import date

import pytest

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

CAR = """
GEICO Auto Insurance Identification Card
Policy Number 6123-45-67-89
Vehicle 2021 Toyota RAV4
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


RENTERS = """
Policy Number:
Named Insured:
Homeowners Declaration Page
Progressive Specialty Insurance Agency
Agent Code:
444738
HO4-778201
SAM RIVERA AND MAYA RIVERA
Plan Type: HO4
Renters Protection Policy
Medical Payments to Others
"""


def test_insurance_card_fields() -> None:
    found = extract("/docs/Dylan_Aetna.pdf", AETNA)
    assert found is not None
    assert found.kind == "health"
    assert found.subject == "Dylan Hayes"
    values = {field.predicate: field.object for field in found.fields}
    assert values["member id"] == "W4815 16234"
    assert values["group number"] == "445566"
    assert values["insurance kind"] == "Health insurance"


def test_renters_policy_does_not_take_the_next_label_as_the_policy_number() -> None:
    found = extract("/docs/4417_Renters_Insurance.pdf", RENTERS)
    assert found is not None
    assert found.kind == "renters"
    assert found.subject == "Sam Rivera and Maya Rivera"
    values = {field.predicate: field.object for field in found.fields}
    assert values["policy number"] == "HO4-778201"
    assert values["insurance kind"] == "Renters insurance"
    assert "policy ends" not in values
    assert "Named" not in values.values()
    assert "4417" not in found.subject


def test_a_hyphenated_car_policy_number_is_still_read() -> None:
    found = extract("/docs/Car_Insurance_Card.pdf", CAR)
    assert found is not None
    assert found.kind == "car"
    values = {field.predicate: field.object for field in found.fields}
    assert values["policy number"] == "6123-45-67-89"
    assert values["insurance kind"] == "Car insurance"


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


def _policy(text: str, path: str = "/docs/Car_Insurance.pdf") -> tuple[str, str | None]:
    found = extract(path, text)
    assert found is not None
    values = {field.predicate: field.object for field in found.fields}
    return found.subject, values.get("policy number")


def test_a_vin_is_not_the_policy_number() -> None:
    text = (
        "Auto Insurance Card\nPolicy Number: 900123456\n"
        "Vehicle VIN 1HGCM82633A004352\nNamed Insured: Sam Rivera\n"
    )
    assert _policy(text) == ("Sam Rivera", "900123456")


def test_a_claims_phone_is_not_the_policy_number() -> None:
    text = "Auto Insurance\nPolicy Number 900123456\nClaims 1-800-555-0199\n"
    assert _policy(text)[1] == "900123456"


def test_column_headings_are_not_the_person_insured() -> None:
    text = (
        "Auto Insurance\nPolicy Number: AB1234567\n"
        "EFFECTIVE DATE EXPIRATION DATE\nNamed Insured: Sam Rivera\n"
    )
    assert _policy(text) == ("Sam Rivera", "AB1234567")


def test_an_agent_code_is_not_the_policy_number() -> None:
    text = (
        "Renters Insurance Declarations\nPolicy Number: Named Insured:\n"
        "901234567\nSam Rivera\nAgent Code: 444738\n"
    )
    assert _policy(text, "/docs/4417_Renters_Insurance.pdf") == ("Sam Rivera", "901234567")


def test_an_unclear_policy_number_is_left_out() -> None:
    text = (
        "Renters Insurance\nMember ID AB12345\nPolicy Number:\nNamed Insured:\n"
        "HO4-778201\nRX9-556677\n"
    )
    assert _policy(text, "/docs/4417_Renters_Insurance.pdf") == ("", None)


def _values(text: str) -> dict[str, str]:
    found = extract("/docs/Insurance.pdf", text)
    assert found is not None
    return {field.predicate: field.object for field in found.fields}


def test_a_homeowners_policy_is_not_called_renters() -> None:
    text = (
        "Homeowners Insurance HO3\nPolicy Number: HX445566\n"
        "Coverage A Dwelling $300,000\nRenters discount: none\n"
    )
    assert _values(text)["insurance kind"] == "Home insurance"


def test_policy_end_is_read_when_labels_and_dates_are_apart() -> None:
    text = (
        "Renters Insurance\nPolicy Number: HX445566\nTransaction date: 3/20/2026\n"
        "03/20/2026\n03/20/2027\nPlan Type: HO4\nPolicy Inception:\nPolicy Expiration:\n"
        "Countersigned 03/19/2026\n"
    )
    assert _values(text)["policy ends"] == "2027-03-20"


def test_policy_end_is_read_beside_its_label() -> None:
    text = "Auto Insurance\nPolicy Number: HX445566\nExpiration Date: 04/30/2027\n"
    assert _values(text)["policy ends"] == "2027-04-30"


def test_unrelated_dates_are_not_a_policy_end() -> None:
    text = (
        "Auto Insurance\nPolicy Number: HX445566\nPolicy Expiration:\n"
        "Printed 04/30/2026\nBorn 01/22/1985\n"
    )
    assert "policy ends" not in _values(text)


def test_the_car_model_is_not_the_policy_number() -> None:
    text = "Auto Insurance\nGroup: 5512\nPolicy Number\n(see reverse)\nMake/Model\nToyota RAV4\n"
    assert "policy number" not in _values(text)


def test_a_group_number_keeps_every_part() -> None:
    text = "Health Insurance\nMember ID: W481516234\nGRP: 123456-012-00001\nPAYER NUMBER 60054\n"
    assert _values(text)["group number"] == "123456-012-00001"


def test_a_cut_short_passport_line_still_gives_every_detail():
    text = f"{LINE1}\nN1234567<7IND9203181F3106110<<<<"
    found = extract("/docs/Kevin_Passport.pdf", text)
    assert {field.predicate for field in found.fields} == {
        "full name", "passport number", "nationality", "sex", "date of birth", "date of expiry",
    }


def test_the_printed_expiry_is_offered_when_the_coded_one_is_misread():
    text = f"Date of Expiry 11/06/2031\nNationality INDIAN\n{LINE1}\nN1234567<7IND9203181F3106119<<<<"
    values = {f.predicate: f.object for f in extract("/docs/Kevin_Passport.pdf", text).fields}
    assert values["passport number"] == "N1234567"
    assert values["date of expiry"] == "2031-06-11"


@pytest.mark.parametrize(
    "card",
    [
        "CLEARVIEW VISION\nMember: Maya Elena Rivera\nMember ID: CV-551902",
        "Vision Insurance\nMember ID: CV-551902\nMember Name\nMAYA ELENA RIVERA",
        "Vision Insurance\nSubscriber Name: RIVERA, MAYA ELENA\nSubscriber ID: CV-551902",
        "Vision Insurance\nName: Maya Elena Rivera  Member ID: CV-551902",
        "Vision Insurance\nMember since 2019\nMember Services 1-800-555-0100\nPolicyholder: Maya Elena Rivera\nMember ID CV-551902",
        "Vision Insurance\nID CV5519 02771\n01 MAYA ELENA RIVERA\n02 SAM RIVERA\nGRP: 33018",
    ],
)
def test_the_person_on_an_insurance_card_is_found(card):
    assert extract("/docs/Vision_Insurance_Card.txt", card).subject == "Maya Elena Rivera"


@pytest.mark.parametrize(
    "card",
    [
        "Vision Insurance\nMember ID: CV-551902\nMember Services 1-800-555-0100",
        "Vision Insurance\nSubscriber ID: CV-551902\nGroup name: Harbor Mills",
        "Vision Insurance\nMember since 2019\nMember ID: CV-551902\nPlan name: Clear Choice",
    ],
)
def test_no_name_is_made_up_for_a_card_without_one(card):
    assert extract("/docs/Vision_Insurance_Card.txt", card).subject == ""


def test_a_card_that_says_only_id_gives_its_member_id():
    found = extract("/docs/Card.pdf", "Aetna\nChoice POS II\nID W1234 56789\n01 MAYA RIVERA\nGRP: 123456-010-00001")
    assert {f.predicate: f.object for f in found.fields}["member id"] == "W1234 56789"
