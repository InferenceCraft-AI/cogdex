"""03/12/2029 is 3 December in India and March 12 in the US."""

from datetime import date

import pytest

from cogdex import dates
from cogdex.birthdays import _from_label
from cogdex.dates import dates_in, reference_block
from cogdex.expiry import expiry_date

TODAY = date(2026, 8, 2)
PASSPORT = (
    "{country}\nPassport No. Z1234567\nSurname\nSHARMA\nDate of Birth\n12/04/1990\n"
    "Place of Issue\n{place}\nDate of Issue\n04/12/2019\nDate of Expiry\n03/12/2029\n"
)


@pytest.fixture
def us_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dates, "_region", lambda: "US")


@pytest.mark.parametrize(
    ("country", "place"),
    [
        ("REPUBLIC OF INDIA", "HYDERABAD"),
        ("Republic of India", "Hyderabad"),
        ("INDIA", "HYDERABAD"),
        ("PASSPORT", "NEW DELHI"),
        ("Nationality: INDIAN", "HYDERABAD"),
        # Renewed abroad: the American address must not win.
        ("REPUBLIC OF INDIA", "CGI HOUSTON\nHouston, TX 77002, USA\nFee $ 80"),
    ],
)
def test_an_indian_passport_is_day_first_on_a_us_mac(us_mac, country: str, place: str) -> None:
    text = PASSPORT.format(country=country, place=place)
    assert dates_in(text) == [date(1990, 4, 12), date(2019, 12, 4), date(2029, 12, 3)]
    assert expiry_date(text) == date(2029, 12, 3)
    assert _from_label(text, "Passport.pdf")[1] == date(1990, 4, 12)
    assert "March" not in reference_block(text, TODAY)


@pytest.mark.parametrize(
    "text",
    [
        "Aadhaar 1234 5678 9012\nDOB: 04/05/1990",
        "INCOME TAX DEPARTMENT GOVT. OF INDIA\nPermanent Account Number\n04/05/1990",
        "Driving Licence\nTELANGANA\n04/05/1990",
        "Mietvertrag\nBeginn 04.05.1990",
        "Total \u20ac 40\n04/05/1990",
    ],
)
def test_other_day_first_papers_stay_day_first_on_a_us_mac(us_mac, text: str) -> None:
    assert dates_in(text) == [date(1990, 5, 4)]


def test_a_page_with_no_clue_follows_the_region(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "Gym membership\nExpires 03/12/2029"
    for region, expected in (
        ("US", date(2029, 3, 12)),
        ("IN", date(2029, 12, 3)),
        ("GB", date(2029, 12, 3)),
        (None, date(2029, 12, 3)),
    ):
        monkeypatch.setattr(dates, "_region", lambda region=region: region)
        assert expiry_date(text) == expected


def test_the_other_reading_is_still_offered(us_mac) -> None:
    block = reference_block("Expires 03/12/2029", TODAY)
    assert "= 12 March 2029" in block
    assert "writes dates day-first it is instead 03 December 2029" in block


def test_us_papers_stay_month_first_in_india(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dates, "_region", lambda: "IN")
    card = "UNITED STATES OF AMERICA\nPERMANENT RESIDENT\nCountry of Birth INDIA\nExpires 04/11/2033"
    assert expiry_date(card) == date(2033, 4, 11)
    assert _from_label("Austin, TX 78704\nDate of birth 04/11/1990", "a.pdf")[1] == date(1990, 4, 11)


def test_an_excerpt_goes_by_the_rest_of_its_document(us_mac) -> None:
    block = reference_block("Valid until 03/12/2029", TODAY, document="Republic of India\nValid until 03/12/2029")
    assert "03 December 2029" in block
    assert "March" not in block
