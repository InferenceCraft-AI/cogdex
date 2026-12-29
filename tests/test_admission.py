"""I-94 numbers and visa classes. Everyone and every number here is made up."""

import pytest

from cogdex.admission import answer, classes, invents_a_class, is_someone_elses
from cogdex.travel import crossings

NOTICE = """NOTICE OF ACTION I-797A
Case Type
I129 - PETITION FOR A NONIMMIGRANT WORKER
Beneficiary A123 456 789
MENON, DEV PRAKASH
Notice Type: Approval Notice
Class: H1B
Valid from 10/01/2025 to 09/30/2028
for the following classifications: CW-1, E-1, E-2, E-3, H-1B, H-3, L-1A, L-1B, O-1, O-2, P-1
Detach This Half for Personal Records
Receipt# IOE0918273645
I-94# 773002114 A3
NAME MENON, DEV PRAKASH
CLASS HIB
VALID FROM 10/01/2025 UNTIL 09/30/2028"""
TOURIST = "B1/B2 VISA\nFull name: Priya Nair\nVisa number: 202498877665\nExpires: 2027-09-11"
TRIPS = (
    "https://i94.cbp.dhs.gov Travel History Results\n1 2019-07-22 Departure CHI\n"
    "2 2018-11-19 Arrival\n2019-07-22 Departure CHI\n2 2018-11-19 Arrival NYC\n"
    "3 2017-02-25 Departure Unavailabl"
)
DOCS = {"/d/Dev_I797.pdf": NOTICE, "/d/Tourist_Visa_Priya.txt": TOURIST, "/d/Dev_Travel_History.pdf": TRIPS}


@pytest.mark.parametrize("question", ["what my i94 number ?", "Whats dev i 94 ?", "What is Dev's I-94 number?"])
def test_the_i94_is_copied_from_the_notice(question):
    reply, files, _ = answer(question, DOCS)
    assert "Dev Prakash Menon's I-94 number is **773002114 A3**" in reply
    assert "H1B" in reply and "30 September 2028" in reply and "B1" not in reply
    assert files == ["Dev_I797.pdf"]


def test_trips_are_still_trips():
    for question in ("Show Dev's I-94 travel history", "Which ports of entry are on my I-94?"):
        assert answer(question, DOCS) is None


def test_no_i94_number_is_said_plainly_not_answered_with_trips():
    only = {"/d/Dev_Travel_History.pdf": TRIPS}
    assert answer("what is my i94 number", only) == ("", [], None)


def test_visa_type_comes_from_the_persons_own_papers():
    reply, files, _ = answer("what is dev visa type?", DOCS)
    assert "**H1B**" in reply and files == ["Dev_I797.pdf"]
    assert answer("When does Dev's visa expire?", DOCS) is None


def test_a_class_from_someone_elses_visa_is_refused():
    made_up = "Dev's I-94 record shows a non-immigrant visitor with a B1/B2 visa."
    assert invents_a_class("Whats dev i 94 ?", made_up, DOCS, ["Dev_I797.pdf"], [])
    # The form's own list of classes is not Dev's class.
    assert invents_a_class("What is Dev's status?", "Dev holds an O-1 visa.", DOCS, [], [])
    assert not invents_a_class("What is Dev's status?", "Dev is in H-1B status.", DOCS, [], [])
    assert not invents_a_class("What visa does Priya have?", "Priya has a B1/B2 visa.", DOCS, [], [])


def test_other_codes_are_not_classes():
    assert classes("Class C licence, RX0001, A3, form H-25") == set()


def test_a_row_cut_off_before_its_port_uses_the_whole_copy():
    ports = {(row.when.isoformat(), row.port) for row in crossings(TRIPS)}
    assert ports == {("2019-07-22", "CHI"), ("2018-11-19", "NYC"), ("2017-02-25", "Unavailable")}


def test_one_persons_trips_are_not_given_for_another():
    passport = "PASSPORT\nFull name: {} MENON\nPassport number: T4082716"
    docs = DOCS | {"/d/Dev_Passport.pdf": passport.format("DEV"), "/d/Anika_Passport.pdf": passport.format("ANIKA")}
    trips = "/d/Dev_Travel_History.pdf"
    assert is_someone_elses("whats anika i94", trips, docs)
    assert not is_someone_elses("Dev's last trip", trips, docs)
    assert not is_someone_elses("When did I visit India?", trips, docs)
