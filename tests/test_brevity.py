"""One fact asked for, one fact given. Everything here is made up."""

import pytest

from cogdex.brevity import shortened


@pytest.mark.parametrize(
    ("question", "answer", "short"),
    [
        (
            "What is the deductible on our home insurance?",
            "The deductible is **$2,500**.\n\nThis applies to all perils and is 2% of Coverage A.",
            "The deductible is **$2,500**.",
        ),
        (
            "When does the car insurance end?",
            "It ends on 15 December 2026.\n\n| End Date | Status |\n| --- | --- |\n| 15 December 2026 | Expired |",
            "It ends on 15 December 2026.",
        ),
        (
            "Will Maya's passport be valid on 1 December 2026?",
            "Yes, it will be valid.\n\n**Fact:** It expires on **14 March 2027**.\n\nTherefore, it has already expired.",
            "Yes, it will be valid. It expires on **14 March 2027**.",
        ),
        (
            "What seat do I have on the flight to Seattle?",
            "You have a seat on the flight to Seattle. Your seat is **9A**. It is by the window.",
            "You have a seat on the flight to Seattle. Your seat is **9A**.",
        ),
    ],
)
def test_nothing_is_added_after_the_fact(question, answer, short):
    assert shortened(question, answer) == short


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("Until when is the rate locked?", "It is locked until **4/16/2013 at 5:00 p.m. EDT**."),
        ("What is Leo's DL number?", "The driver's license number is 4d. DL: 41827365."),
        ("When is the meeting?", "The meeting is at 7 p.m. on 11 January."),
        ("Who is Ava's doctor?", "Ava's doctor is Dr. Lena Okafor."),
        ("What medication does Biscuit take?", "Biscuit takes Apoquel 5.4 mg. He also takes fish oil."),
        ("How much is the ticket?", "The ticket is $38. However, it is $63 after 30 days."),
        ("How much is the property tax, and when is it due?", "It is $6,412.80.\n\nIt is due on 31 January."),
        ("Summarise the minutes", "The board met on 9 October.\n\nThe fence was approved."),
        ("Draft an email to my landlord", "Dear Elena,\n\nThe tap leaks at 512 Salado Street.\n\nSam"),
        ("What is on the card?", "Here are the details:\n\n| Field | Value |\n| --- | --- |\n| ID | 7 |"),
    ],
)
def test_what_belongs_to_the_answer_stays(question, answer):
    assert shortened(question, answer) == answer
