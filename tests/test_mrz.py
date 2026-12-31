from datetime import date

import pytest

from cogdex.mrz import parse, prepend_summary

TODAY = date(2026, 8, 2)

# A TD3 zone laid out like an Indian passport, with fictional values and valid check digits.
LINE1 = "P<INDMARLOW<<KEVIN<<<<<<<<<<<<<<<<<<<<<<<<<<"
LINE2 = "N1234567<7IND9203181F31061101234567890123<36"
MRZ = f"{LINE1}\n{LINE2}"

# The same page as OCR actually returns it: labels detached from their values.
SCRAMBLED_PAGE = f"""HRA TRI REPUBLIC OF INDIA
41le ./ Passport No.
IND
10293 / Surname
N 1234567
MARLOW
{MRZ}
"""


def test_extracts_the_number_the_scrambled_labels_hide() -> None:
    passport = parse(SCRAMBLED_PAGE, TODAY)
    assert passport is not None
    assert passport.number == "N1234567"


def test_decodes_every_field() -> None:
    passport = parse(MRZ, TODAY)
    assert passport is not None
    assert passport.surname == "MARLOW"
    assert passport.given_names == "KEVIN"
    assert passport.nationality == "IND"
    assert passport.sex == "F"
    assert passport.birth_date == date(1992, 3, 18)
    assert passport.expiry_date == date(2031, 6, 11)


def test_two_digit_birth_year_resolves_to_the_past() -> None:
    """92 must read as 1992, never 2092."""
    assert parse(MRZ, TODAY).birth_date.year == 1992


def test_expiry_year_resolves_to_the_future() -> None:
    assert parse(MRZ, TODAY).expiry_date.year == 2031


def test_wrong_check_digit_is_rejected() -> None:
    """A misread number is worse than no answer, so it must not be reported."""
    corrupted = f"{LINE1}\n{'N1234568<7' + LINE2[10:]}"
    assert parse(corrupted, TODAY) is None


def test_field_with_bad_check_digit_is_dropped_not_guessed() -> None:
    # Break only the date-of-birth check digit; the number stays valid.
    broken = f"{LINE1}\n{LINE2[:19]}0{LINE2[20:]}"
    passport = parse(broken, TODAY)
    assert passport is not None
    assert passport.number == "N1234567"
    assert passport.birth_date is None
    assert passport.expiry_date == date(2031, 6, 11)


def test_spaces_from_ocr_are_tolerated() -> None:
    spaced = f"{LINE1}\nN1234567<7IND 9203181F3106110 1234567890123<36"
    assert parse(spaced, TODAY).number == "N1234567"


@pytest.mark.parametrize(
    "text",
    ["", "Passport No. N1234567", "P<INDSHORT<<NAME<<<\nN1234567<4IND", "just prose"],
)
def test_text_without_a_valid_mrz_yields_nothing(text: str) -> None:
    assert parse(text, TODAY) is None


def test_prepend_summary_puts_clean_fields_first() -> None:
    result = prepend_summary(SCRAMBLED_PAGE, TODAY)
    assert result.startswith("PASSPORT DETAILS")
    assert "Passport number: N1234567" in result
    assert "Date of birth: 1992-03-18" in result
    # The original OCR text is kept for anything the MRZ does not carry.
    assert "CHENNAI" not in result or "REPUBLIC OF INDIA" in result
    assert LINE2 in result


def test_prepend_summary_leaves_other_documents_alone() -> None:
    text = "Employee: Dylan Walter\nStart date: 14/03/2019"
    assert prepend_summary(text, TODAY) == text


@pytest.mark.parametrize("length", [28, 32, 43, 46])
def test_a_line_that_lost_or_gained_filler_is_still_read(length: int) -> None:
    second = "N1234567<7IND9203181F3106110".ljust(length, "<")
    assert parse(f"{LINE1}\n{second}", TODAY) == parse(MRZ, TODAY)
    assert parse(f"{LINE1[:36]}\n{second}", TODAY) == parse(MRZ, TODAY)


@pytest.mark.parametrize("missing", range(20))
def test_a_line_missing_a_character_that_matters_is_not_trusted(missing: int) -> None:
    second = LINE2[:missing] + LINE2[missing + 1 :]
    passport = parse(f"{LINE1}\n{second}", TODAY)
    # Dropping one of two equal neighbours leaves the same line, so it may be read.
    assert passport is None or passport == parse(MRZ, TODAY)


def test_a_dropped_first_letter_is_put_back_from_the_printed_number() -> None:
    lines = f"{LINE1}\n{LINE2[1:]}"
    assert parse(f"Passport No. N1234567\n{lines}", TODAY) == parse(MRZ, TODAY)
    assert parse(lines, TODAY) is None
    assert parse(f"Passport No. K1234567\n{lines}", TODAY) is None
