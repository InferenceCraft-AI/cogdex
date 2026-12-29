"""A member ID on its own does not make a card health insurance."""

import pytest

from cogdex import insurance
from cogdex.extract import extract


@pytest.mark.parametrize(
    "text",
    [
        "Northside Gym\nMembership card\nMember ID: 204417\nRenews 1 March 2027",
        "Lakeside Health Club\nMember ID: 204417\nMonthly fee $40",
        "Peak Health & Fitness\nMember ID 88210\nMembership will auto renew",
        "Northside Gym\nMember ID: 204417\nAsk for medical advice before you start",
        "City Library\nMember ID: 7718234\nBooks due in 21 days",
        "SkyWay frequent flyer\nMember ID 55120934",
        "Member ID 55120934\nMembership will auto renew",
    ],
)
def test_other_memberships_are_not_insurance(text):
    assert insurance.classify(text) is None
    assert extract("/docs/Membership.txt", text) is None


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Aetna\nMember ID W1234 56789\nGrp: 0885521", "health"),
        ("Cigna\nMember ID U7781234", "health"),
        ("Member ID: XK100200\nRxBIN 610279", "health"),
        ("Member ID: XK100200\nGroup number: 55120\nOffice visit copay $20", "health"),
        ("Sunrise Health Plan\nMember ID 4455667", "health"),
        ("Clearview Vision Insurance\nMember ID CV-551902", "vision"),
        ("Delta Dental PPO\nMember ID 5512", "dental"),
    ],
)
def test_real_insurance_cards_still_are(text, kind):
    assert insurance.classify(text) == kind
