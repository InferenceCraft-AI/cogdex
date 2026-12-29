"""An answer may only state what its documents print. Everything here is made up."""

from datetime import date

import pytest

from cogdex.grounded import checked, is_lookup

TODAY = date(2026, 11, 14)
NOTICE = (
    "Beneficiary MENON, DEV PRAKASH\nClass: H1B\nValid from 10/01/2025 to 09/30/2028\n"
    "Petitioner CASCADE GRID SYSTEMS LLC\nFiling fee $1,440.00\nDate of birth 11 Mar 1984"
)


def check(answer: str, question: str = "What is Dev's status?") -> str | None:
    return checked(answer, [NOTICE], question, TODAY)


@pytest.mark.parametrize(
    "answer",
    [
        "Dev is a visitor with a B1/B2 visa.",
        "The petitioner is Brightline Analytics.",
        "The notice is valid until 30 September 2029.",
        "The filing fee was $1,540.",
        "Dev's receipt number is IOE0918273645.",
        "Dev is 52 years old.",
    ],
)
def test_anything_not_printed_is_refused(answer):
    assert check(answer) is None


@pytest.mark.parametrize(
    "answer",
    [
        "Dev holds an **H-1B** visa.",
        "The petitioner is Cascade Grid Systems LLC.",
        "Dev's notice is valid until 30 September 2028.",
        "The fee was $1,440.",
        "Dev is 42 years old.",
        "| Field | Value |\n| --- | --- |\n| Class | H1B |\n| Valid Until | 2028-09-30 |",
    ],
)
def test_what_is_printed_or_worked_out_in_code_stands(answer):
    assert check(answer) == answer


def test_only_the_doubtful_row_is_left_out_and_it_says_so():
    kept = check(
        "Here are the details:\n\n| Field | Value |\n| --- | --- |\n| Class | H1B |\n| Salary | $98,000 |"
    )
    assert "H1B" in kept and "98,000" not in kept
    assert "left out 1 line" in kept


def test_nothing_is_left_of_a_table_of_inventions():
    assert check("Here are the details:\n\n| Field | Value |\n| --- | --- |\n| Salary | $98,000 |") is None


def test_letters_are_not_lookups():
    assert not is_lookup("Draft an email to my landlord")
    assert not is_lookup("make it shorter")
    assert is_lookup("What is the landlord's email address?")


def test_a_two_digit_year_may_be_written_out():
    page = ["TRADESHOW\nDate: 3/18/97"]
    asked = "What date is the tradeshow?"
    assert checked("The tradeshow was on March 18, 1997.", page, asked, TODAY)
    assert checked("The tradeshow was on March 19, 1997.", page, asked, TODAY) is None
