from datetime import date

from cogdex.dates import describe, reference_block

TODAY = date(2026, 8, 2)


def test_age_is_not_rounded_up_before_the_birthday() -> None:
    # Born 5 Sep 1985, asked on 2 Aug 2026: a month short of turning 41.
    assert "40 years old" in describe(date(1985, 9, 5), TODAY)


def test_age_counts_the_birthday_once_it_has_passed() -> None:
    assert "41 years old" in describe(date(1985, 7, 6), TODAY)


def test_future_date_is_reported_as_not_passed() -> None:
    described = describe(date(2027, 5, 19), TODAY)
    assert "not passed yet" in described
    assert "ago" not in described


def test_past_date_is_reported_as_elapsed() -> None:
    assert "ago" in describe(date(2020, 1, 1), TODAY)


def test_same_day_is_today() -> None:
    assert describe(TODAY, TODAY) == "today"


def test_ambiguous_numeric_date_offers_both_readings() -> None:
    block = reference_block("Date of Birth 05/09/1985", TODAY)
    assert "05 September 1985" in block
    assert "09 May 1985" in block


def test_a_month_first_document_settles_its_ambiguous_dates() -> None:
    """"07/22/2025" can only be month-first, which fixes the reading of "09/11/2028"."""
    block = reference_block("Iss: 07/22/2025 Exp: 09/11/2028", TODAY)
    assert "11 September 2028" in block
    assert "09 November 2028" not in block
    assert "month-first" not in block


def test_a_day_first_document_settles_its_ambiguous_dates() -> None:
    block = reference_block("Issued 19/05/2019 Expires 09/11/2028", TODAY)
    assert "09 November 2028" in block
    assert "11 September 2028" not in block


def test_ambiguity_survives_when_the_document_gives_no_clue() -> None:
    """With nothing to disambiguate against, both readings must still be offered."""
    block = reference_block("Date of Birth 05/09/1985", TODAY)
    assert "05 September 1985" in block
    assert "09 May 1985" in block


def test_unambiguous_numeric_date_has_one_reading() -> None:
    block = reference_block("Date of Expiry 19/05/2027", TODAY)
    assert "19 May 2027" in block
    assert "month-first" not in block


def test_iso_and_textual_dates_are_parsed() -> None:
    block = reference_block("issued 2019-03-11 and 15 JAN 2024 and March 4, 2001", TODAY)
    assert "11 March 2019" in block
    assert "15 January 2024" in block
    assert "04 March 2001" in block


def test_impossible_dates_are_ignored() -> None:
    assert reference_block("serial 99/99/2020 and code 45/13/1999", TODAY) == ""


def test_text_without_dates_yields_no_block() -> None:
    assert reference_block("Passport No N1234567, Chennai", TODAY) == ""


def test_repeated_literal_appears_once() -> None:
    block = reference_block("19/05/2027 ... valid until 19/05/2027", TODAY)
    assert block.count("19 May 2027") == 1


def test_out_of_range_years_are_ignored() -> None:
    assert reference_block("part number 12/12/1200", TODAY) == ""


def test_a_us_document_reads_ambiguous_dates_month_first() -> None:
    """A Texas policy "08/01/2027" is 1 August, not 8 January."""
    block = reference_block("Policy period  08/01/2026 to 08/01/2027\nAustin, TX 78704", TODAY)
    assert "01 August 2027" in block
    assert "January" not in block


def test_each_date_carries_the_field_it_was_printed_under() -> None:
    block = reference_block(
        "Date of birth  19 NOV 1986\nDate of issue / Date de délivrance  18 MAY 2020", TODAY
    )
    assert '"18 MAY 2020" [Date of issue / Date de délivrance]' in block
    assert '"19 NOV 1986" [Date of birth]' in block


def test_a_green_card_reads_month_first_even_when_it_names_another_country() -> None:
    from datetime import date

    from cogdex.expiry import expiry_date

    card = (
        "PERMANENT RESIDENT CARD\nUSCIS# 218-604-977\nCountry of Birth India IND\n"
        "Card Expires 04/11/2033\nResident Since 04/11/2019"
    )
    block = reference_block(card, TODAY)
    assert "11 April 2033" in block
    assert "November" not in block
    assert expiry_date(card) == date(2033, 4, 11)


def test_a_day_that_cannot_be_a_month_still_settles_a_us_form() -> None:
    block = reference_block("USCIS notice\nIssued 19/05/2019 Expires 09/11/2028", TODAY)
    assert "09 November 2028" in block
