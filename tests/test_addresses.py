"""Addresses in Indian passports. Everyone here is made up."""

import pytest

from cogdex.addresses import answer, indian_address, is_not_one

BIO = "PASSPORT\nFull name: DEV PRAKASH MENON\nPassport number: T4082716\nDate of expiry: 2029-08-18\n"
NO_LABEL = BIO + (
    "xy / Name of Mother\nLATHA\nqz 9 / Name of Spouse\n"
    "NEW. 14 OLD. 9, LOTUS TEMPLE ST\nVELAMPUR, SALEM - 636001\nTAMIL NADU, INDIA\nxx x. ab\n"
    # The next passage repeats the end of the last one.
    " 14 OLD. 9, LOTUS TEMPLE ST\nVELAMPUR, SALEM - 636001\nTAMIL NADU, INDIA\n/ File No.\nMAAZ12345678"
)
LABELLED = BIO.replace("DEV PRAKASH", "ANIKA") + (
    "/ Name of Spouse\nDEV PRAKASH MENON\nabc / Address\n12/4 LAKE VIEW ROAD\nT4082716\n"
    "VELAMPUR, SALEM\nPIN: 636001, TAMIL NADU, INDIA\n/ Old Passport No."
)
DOCS = {"/d/Dev_Passport.pdf": NO_LABEL, "/d/Anika_Passport.pdf": LABELLED}


def test_an_address_is_found_with_or_without_its_label():
    assert indian_address(NO_LABEL) == (
        "NEW. 14 OLD. 9, LOTUS TEMPLE ST, VELAMPUR, SALEM - 636001, TAMIL NADU, INDIA"
    )
    assert indian_address(LABELLED) == (
        "12/4 LAKE VIEW ROAD, VELAMPUR, SALEM, PIN: 636001, TAMIL NADU, INDIA"
    )


def test_a_place_of_birth_is_not_an_address():
    assert indian_address("Place of Birth\nSALEM, TAMIL NADU\nREPUBLIC OF INDIA") is None


@pytest.mark.parametrize(
    "question", ["what is dev india address ?", "What is Dev's home address in India?", "address in Dev's passport"]
)
def test_the_right_persons_address_is_given(question):
    reply, files, _ = answer(question, DOCS)
    assert "LOTUS TEMPLE" in reply and files == ["Dev_Passport.pdf"]


@pytest.mark.parametrize("question", ["What is Dev's address?", "What is Leo's address in India?", "Dev's email address in India"])
def test_other_questions_are_left_to_the_documents(question):
    assert answer(question, DOCS) is None


def test_a_form_number_is_not_an_address():
    asked = "what is dev india address ?"
    assert is_not_one(asked, "Dev India address: 7730021145 A3")
    assert is_not_one(asked, "Dev lives at 72 Wren Ct, Boulder, CO 80302.")
    assert not is_not_one("Where does Dev live?", "Dev lives at 72 Wren Ct, Boulder, CO 80302.")
    assert not is_not_one("When does Dev's passport expire?", "7730021145 A3")
