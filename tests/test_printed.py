"""Details printed beside their labels, on IDs with no coded lines. All fictional."""

import pytest

from cogdex import review
from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.extract import extract
from cogdex.memory.episodic import EpisodicMemory


def values(name: str, text: str) -> dict[str, str]:
    found = extract(f"/docs/{name}", text)
    assert found is not None
    return {"about": found.subject, **{f.predicate: f.object for f in found.fields}}


LABELLED = """PASSPORT DETAILS
Full name: MAYA ELENA RIVERA
Surname: RIVERA
Given names: MAYA
Passport number: A47291836
Nationality: USA
Sex: F
Date of birth: 1988-05-02
Date of expiry: 2027-03-14
Place of birth: Oregon, U.S.A.
Date of issue: 2017-03-15"""


def test_a_passport_without_coded_lines_gives_every_printed_detail():
    assert values("Passport_Maya.txt", LABELLED) == {
        "about": "Maya Elena Rivera",
        "full name": "Maya Elena Rivera",
        "passport number": "A47291836",
        "nationality": "USA",
        "sex": "F",
        "date of birth": "1988-05-02",
        "date of expiry": "2027-03-14",
    }


def test_labels_in_two_languages_and_values_on_the_next_line():
    bilingual = values(
        "Passport.pdf",
        "PASSPORT\nPassport No. / No. du Passeport  A47291836\nSurname / Nom  RIVERA\n"
        "Given Names / Prénoms  MAYA\nDate of birth / Date de naissance  02 MAY 1988\n"
        "Sex / Sexe  F\nDate of expiration / Date d'expiration  14 MAR 2027",
    )
    assert bilingual["about"] == "Maya Rivera"
    assert bilingual["passport number"] == "A47291836"
    assert (bilingual["sex"], bilingual["date of birth"]) == ("F", "1988-05-02")
    stacked = values(
        "Passport.pdf",
        "REPUBLIC OF INDIA\nPASSPORT\nPassport No.\nT4082716\nSurname\nMENON\nGiven Names\n"
        "DEV PRAKASH\nDate of Birth 11/03/1984\nDate of Issue 19/08/2019\nDate of Expiry 18/08/2029",
    )
    assert stacked["about"] == "Dev Prakash Menon"
    assert (stacked["passport number"], stacked["date of birth"]) == ("T4082716", "1984-03-11")


@pytest.mark.parametrize(
    "text",
    [
        "DRIVER LICENSE\nName: Leo James Rivera\nLicence number: 41827365\nDate of birth: 15 JUL 1991\nExpires: 02 JUN 2027",
        "TEXAS\nDRIVER LICENSE\nDL 41827365\nRIVERA\nLEO JAMES\n2214 ELM CREEK DR\nDOB 07/15/1991\nISS 06/02/2019\nEXP 06/02/2027",
        "DRIVER LICENSE\n4d DL NO 41827365\n1 RIVERA\n2 LEO JAMES\n8 1190 SE ALDER ST\n3 DOB 07/15/1991\n4b EXP 06/02/2027",
    ],
)
def test_a_licence_gives_name_number_and_birth_date(text):
    assert values("Licence.pdf", text) == {
        "about": "Leo James Rivera",
        "full name": "Leo James Rivera",
        "licence number": "41827365",
        "date of birth": "1991-07-15",
        "date of expiry": "2027-06-02",
    }


def test_a_visa_scan_with_misread_labels():
    found = values(
        "Visa.pdf",
        "VISA\nSurneme\nRIVERA\nGiven Neme\nLEO JAMES\nPassport Number\nD8811024\nIssue Date\n22SEP2025\n"
        "Control Number\n20251345678901\nBirth Date\nNationality\n15JUL1991\nIND\nExpiration Date\n14OCT2028",
    )
    assert found["about"] == "Leo James Rivera"
    assert found["visa control number"] == "20251345678901"
    assert (found["date of birth"], found["date of expiry"]) == ("1991-07-15", "2028-10-14")
    # The visa may outlive the passport it names.
    assert "passport number" not in found


def test_an_approval_notice_names_the_beneficiary_not_the_employer():
    found = values(
        "I797.pdf",
        "NOTICE OF ACTION I-797A\nReceipt Number\nIOE0918273645\nPetitioner\nCASCADE GRID SYSTEMS\n"
        "Beneficiary A123 456 789\nMENON, DEV PRAKASH\nNotice Type: Approval Notice\n"
        "Valid from 10/01/2025 to 09/30/2028",
    )
    assert (found["about"], found["receipt number"]) == ("Dev Prakash Menon", "IOE0918273645")


def test_an_unclear_number_is_left_blank():
    found = values("Passport.pdf", LABELLED + "\nPassport number: B11223344")
    assert "passport number" not in found


def test_a_statement_is_not_an_id():
    assert extract("/docs/Card.txt", "CREDIT CARD STATEMENT\nDriver license on file\nName: Maya Rivera") is None


def test_the_pharmacy_group_is_not_the_group_number():
    card = "Aetna\nChoice POS II\nID W1234 56789\n01 MAYA RIVERA\nCVS RXBIN 001122\n{}\nPAYER NUMBER 60054\nGRP: 123456-010-00001"
    for pharmacy in ("RXPCN ADV RXGROUP RX0001", "Rx Group: RX0001", "RXGRP RX0001"):
        assert values("Card.pdf", card.format(pharmacy))["group number"] == "123456-010-00001"


def test_saving_again_under_the_full_name_leaves_no_second_person(tmp_path):
    conn = Database(tmp_path / "test.db", embedding_dim=Settings().embedding_dim).__enter__()
    memory = EpisodicMemory(conn)
    path = "/docs/Passport_Maya.txt"
    first = review.upsert_from_text(conn, path, LABELLED)
    review.confirm(conn, first.id, "Maya", first.fields)
    other = review.upsert_from_text(conn, "/docs/Passport_Copy.txt", LABELLED)
    review.confirm(conn, other.id, "Maya R", other.fields)
    conn.execute("DELETE FROM reviews")
    again = review.upsert_from_text(conn, path, LABELLED)
    review.confirm(conn, again.id, again.subject, again.fields)
    assert {f["subject"] for f in memory.recall()} == {"Maya Elena Rivera", "Maya R"}


US_VISA = (
    "VISA\nIssuing Post Name\nLISBON\nSurname\nRIVERA\nGiven Name\nLEO JAMES\nPassport Number\nD8811024\n"
    "Issue Date\n22SEP2025\nControl Number\n20251345678901\nVisa Type /Class\nR\nH1B\nBirth Date\nNationality\n"
    "15JUL1991\nIND\nExpiration Date\n14OCT2028\nK4410982\nPN-CASCADE GRID\n"
    "VNUSARIVERA<<LEO<JAMES<<<<<<<<<<<<\nD8811024<8IND9107155M2810148H1MDR"
)


def test_the_unlabelled_red_number_is_the_visa_number():
    found = values("Visa.pdf", US_VISA)
    assert found["visa number"] == "K4410982"
    assert found["visa control number"] == "20251345678901"
    assert (found["visa type"], found["date of issue"]) == ("H1B", "2025-09-22")


def test_a_visa_number_is_not_guessed():
    # Without the red number, the passport's is not offered in its place.
    assert "visa number" not in values("Visa.pdf", US_VISA.replace("K4410982\n", "D8811024\n"))
    assert "visa number" not in values("Visa.pdf", US_VISA.replace("K4410982\n", "K4410982\nK4410983\n"))


def test_a_border_stamp_is_not_the_issue_date():
    found = values("Visa.pdf", "DEPARTURE\n03 JUL 2026\n" + US_VISA)
    assert found["date of issue"] == "2025-09-22"


def test_an_approval_notice_has_a_start_an_end_and_a_receipt_number():
    page = (
        "NOTICE OF ACTION I-797A\nReceipt Number\nReceived Date\nNotice Type: Approval Notice\n"
        "Beneficiary A123 456 789\nMENON, DEV PRAKASH\nValid from 10/01/2025 to 09/30/2028\n"
        "Receipt# 10E0918273645\nVALID FROM 10/01/2025 UNTIL 09/30/2028\nReceipt Number 1080918273645"
    )
    found = values("I797.pdf", page)
    assert found["receipt number"] == "IOE0918273645"
    assert (found["start date"], found["date of expiry"]) == ("2025-10-01", "2028-09-30")
    # Two reads that disagree on the digits are left blank.
    assert "receipt number" not in values("I797.pdf", page.replace("1080918273645", "1080918273646"))
