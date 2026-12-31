"""An amount keeps the label it is printed beside. Everything here is made up."""

import pytest

from cogdex.amounts import corrected, in_printed_currency

LEASE = "Mietvertrag\nDie monatliche Kaltmiete beträgt 890 Euro. Die Kaution beträgt 2.670 Euro."
POLICY = (
    "Coverage A  Dwelling  $420,000\nCoverage E  Personal liability  $300,000\n"
    "All other perils deductible  $2,500\nAnnual premium  $2,946"
)


@pytest.mark.parametrize(
    ("question", "answer", "page", "right"),
    [
        ("How much is the deposit for the flat?", "The monthly cold rent (deposit) is **890 Euro**.", LEASE, "2.670 Euro"),
        ("How much is the deposit?", "890 Euro", LEASE, "2.670 Euro"),
        ("What is our deductible?", "The deductible for coverage E is $300,000. The deductible for all other perils is $2,500.", POLICY, "$2,500"),
        ("What is the premium?", "The premium is $2,500.", POLICY, "$2,946"),
    ],
)
def test_the_amount_printed_for_what_was_asked_is_given(question, answer, page, right):
    fixed = corrected(question, answer, [page])
    assert right in fixed and "890" not in fixed and "300,000" not in fixed


@pytest.mark.parametrize(
    ("question", "answer", "page"),
    [
        ("How much is the rent and the deposit?", "The rent is 890 Euro and the deposit is 2,670 Euro.", LEASE),
        ("How much dwelling coverage do we have?", "We have $420,000 in Dwelling coverage.", POLICY),
        ("How much is our rent?", "Our rent is $2,385.", "Base rent $2,300\nParking fee $85\nTotal due $2,385"),
        ("How much is the deposit?", "The deposit is $500.", "Deposit\n$500\nRent\n$900"),
        ("When does the lease end?", "It ends on 31 July.", LEASE),
        # Nothing on the page says what 740 is.
        ("What is the deposit?", "The deposit is $740.", "Invoice 12 $740\nDeposit $100"),
    ],
)
def test_right_or_unclear_labels_are_left_alone(question, answer, page):
    assert corrected(question, answer, [page]) == answer


def test_two_possible_amounts_are_not_chosen_between():
    page = "Pet deposit $300\nSecurity deposit $900\nRent $1,200"
    assert corrected("How much is the deposit?", "The deposit is $1,200.", [page]) is None


def test_the_currency_is_the_one_on_the_page():
    asked = "How much is the deposit?"
    assert in_printed_currency(asked, "It is $2,670.", [LEASE]) == "It is €2,670."
    assert in_printed_currency(asked, "It is $46,000.", ["Total 46,000"]) == "It is 46,000."
    assert in_printed_currency(asked, "It is $2,500.", [POLICY]) == "It is $2,500."
    assert in_printed_currency(asked, "It is 2,670 Euro.", [LEASE]) == "It is 2,670 Euro."
