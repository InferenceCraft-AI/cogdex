"""One place's details must not answer for another. Everything here is made up."""

import pytest

from cogdex.places import is_another_place

NOTE = "wifi at the cabin: PineLodge5G\npassword maple-otter-88\nKey is under the blue flowerpot\nCall Greg about the boiler"
REPLY = "The wifi password is maple-otter-88."


@pytest.mark.parametrize(
    "place", ["at home", "at the office", "for our apartment", "at Greg's house", "at the lake house"]
)
def test_the_cabins_password_is_only_the_cabins(place):
    assert is_another_place(f"What's the wifi password {place}?", REPLY, [NOTE])


@pytest.mark.parametrize(
    "question",
    ["What's the wifi password at the cabin?", "wifi password for the cottage", "What's the wifi password?"],
)
def test_the_right_place_or_none_named_is_answered(question):
    assert not is_another_place(question, REPLY, [NOTE])


def test_a_page_that_names_no_place_is_not_doubted():
    bill = "LAKEVIEW ELECTRIC\nService address 418 Juniper Lane\nAmount due $84.10"
    assert not is_another_place("How much is the electricity at home?", "$84.10 is due.", [bill])


def test_a_house_is_a_home_and_both_places_on_a_page_are_left_to_the_model():
    assert not is_another_place("wifi password at home?", "It is fern-9.", ["wifi at the house: fern-9"])
    both = "wifi at home: fern-9\n\nwifi at the cabin: maple-otter-88"
    assert not is_another_place("wifi password at home?", "It is fern-9.", [both])


def test_someones_own_house_is_answered_when_the_note_names_them():
    note = "Greg, wifi at the house: fern-9"
    assert not is_another_place("wifi password at Greg's house?", "It is fern-9.", [note])


def test_home_insurance_is_not_a_place():
    page = "Homeowners policy\nTheft at work: $500"
    assert not is_another_place("What is the limit for home insurance?", "It is $500.", [page])
