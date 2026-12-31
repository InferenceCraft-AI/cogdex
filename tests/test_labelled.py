"""A value read from beside its label, without the model. Everything here is made up."""

import pytest

from cogdex import labelled

DOCUMENTS = {
    "/x/LeoJames_Rivera_DriversLicence.pdf": (
        "Texass\nDRIVER LICENSE\n4d. DL: 41827365\n3. DOB: 07/15/1991\n9. Class: C\n4b. Exp: 06/02/2027\n"
        "RIVERA\nLEO JAMES\n8. 418 JUNIPER LANE\nAUSTIN, TX 78704\nCLASS: C-Single w/ GVWR"
    ),
    "/x/Maya_Drivers_Licence.txt": (
        "DRIVER LICENSE\nFull name: Maya Elena Rivera\nDL number: 55291803\nExpires: 05/02/2028"
    ),
    "/x/Gas_Bill.txt": (
        "LONE STAR GAS\nBill date  10/16/2026\nCustomer  Sam Rivera and Maya Rivera\nAccount number  GS-4402918\n"
        "Due date  11/26/2026\nAMOUNT DUE  $57.82"
    ),
    "/x/Water_Bill.txt": "LAKEVIEW WATER\nLakeview Water  Account WATER-118\nCustomer  Sam Rivera\nAccount number  88-1204\nDue date  11/06/2026",
    "/x/Library_Card.txt": "RIVERSIDE LIBRARY\nCard holder: Ava Rivera\nMember: Ava Rivera\nBarcode: 21188004417",
    "/x/Boiler_Service.txt": "BOILER SERVICE REPORT\nEngineer: Tom Hale\nSerial number: BX-20-7741\nPressure  1.4 bar",
}
KNOWN = {"leo", "maya", "sam", "ava", "gas", "water", "library", "boiler"}


def ask(question, saved=None):
    found = labelled.answer(question, DOCUMENTS, KNOWN, saved)
    return found[0] if found else None


@pytest.mark.parametrize(
    ("question", "value"),
    [
        ("whats Leo\u2019s DL number?", "41827365"),
        ("What is Leo's driver's license number?", "41827365"),
        ("Maya's driving licence number", "55291803"),
        ("When does Leo's license expire?", "2 June 2027"),
        ("What's our gas account number?", "GS-4402918"),
        ("When is the water bill due?", "11/06/2026"),
        ("What's the barcode on Ava's library card?", "21188004417"),
        ("What is the boiler serial number?", "BX-20-7741"),
        ("who is the boiler engineer?", "Tom Hale"),
        ("When is the gas bill due?", "26 November 2026"),
    ],
)
def test_any_kind_of_document(question, value):
    assert value in ask(question)


@pytest.mark.parametrize(
    "question",
    [
        "What is the account number?",  # two bills
        "What is the driver's license number?",  # two people
        "What is Sam's driver's license number?",  # not in the documents
        "What is Leo's wife's driver's license number?",
        "What is the serial number of the dishwasher?",
        "Has Leo's license expired?",
        "How much is the gas bill?",
        "How much is the Lakeview water bill?",
        "How much is the gas account number?",
        "What are all the account numbers?",
        "What's the electric account number?",
        "What is Ava's boiler serial number?",
    ],
)
def test_anything_unclear_is_left_alone(question):
    assert ask(question) is None


def test_a_value_the_user_corrected_wins():
    saved = {("/x/Gas_Bill.txt", "account number"): "GS-4402919"}
    assert "GS-4402919" in ask("What's our gas account number?", saved)


def test_a_table_row_is_not_a_label():
    page = {"/x/Shots.txt": "Vaccine  Dose  Date given\nMMR  1  04/25/2020\nMMR  2  05/10/2023"}
    assert labelled.answer("When was the MMR?", page, set()) is None


def test_an_approval_notice_by_its_own_dates():
    page = {
        "/x/Dev_I797.txt": "# NOTICE OF ACTION I-797A #\nNotice Type: Approval Notice\nBeneficiary A123 456 789\n"
        "MENON, DEV PRAKASH\nReceipt Number\nIOE0918273645\nValid from 10/01/2025 to 09/30/2028"
    }

    def said(question):
        return labelled.answer(question, page, {"dev"})[0]

    assert "expires on **30 September 2028**" in said("When does Dev's I-797 end?")
    assert "approval notice start date is **1 October 2025**" in said("When does Dev's I-797 start?")
    assert "IOE0918273645" in said("Receipt number on Dev's I-797")
