"""One identity document's date must not answer for another. Everyone here is made up."""

import pytest

from cogdex import iddates, review
from cogdex.db.connection import migrate_expiry_labels
from cogdex.extract import ExtractedField

PASSPORT = (
    "REPUBLIC OF INDIA PASSPORT\nSurname: MEHTA\nGiven Names: ROHAN KUMAR\nPassport No: Z1234567\n"
    "Date of Issue: 11/06/2021\nDate of Expiry: 10/06/2031\n"
)
VISA = "UNITED STATES VISA\nGiven Names: ROHAN KUMAR\nVisa Type H1B\nExpiration Date 21SEP2028\n"
NOTICE = (
    "Form I-797A, Notice of Action\nBeneficiary: MEHTA, ROHAN KUMAR\n"
    "Valid from 10/01/2025 to 09/21/2028\nThe passport must remain valid. This is not a visa.\n"
)
OTHER = "REPUBLIC OF INDIA PASSPORT\nGiven Names: LEELA\nDate of Expiry: 03/04/2030\n"
DOCS = {
    "/d/Rohan_Passport.pdf": PASSPORT,
    "/d/Rohan_Visa.pdf": VISA,
    "/d/Rohan_I797.pdf": NOTICE,
    "/d/Leela_Passport.pdf": OTHER,
}
BARE = [{"subject": "Rohan", "predicate": "date of expiry", "object": "2028-09-21"}]
ASK = "When does Rohan\u2019s passport expire?"
WRONG = "Rohan's passport expires on **21 September 2028**."


def without(*names):
    return {path: text for path, text in DOCS.items() if not any(n in path for n in names)}


def test_a_visa_date_is_replaced_by_the_passports_own():
    reply, files, _ = iddates.check(ASK, WRONG, DOCS, BARE, ["Rohan_I797.pdf"])
    assert "10 June 2031" in reply
    assert files == ["Rohan_Passport.pdf"]


def test_without_the_passport_there_is_no_answer():
    documents = without("Rohan_Passport")
    assert iddates.check(ASK, WRONG, documents, BARE, ["Rohan_I797.pdf"])[0] == ""
    assert iddates.check(ASK, WRONG, {}, BARE, ["Memory"])[0] == ""


def test_yes_or_no_from_an_approval_notice_is_not_an_answer():
    question = "Is Rohan's passport still valid?"
    cited = ["Rohan_I797.pdf"]
    assert iddates.check(question, "Yes, it is.", without("Passport"), [], cited)[0] == ""
    assert "10 June 2031" in iddates.check(question, "Yes, it is.", DOCS, [], cited)[0]


def test_another_persons_passport_date_is_replaced():
    reply, files, _ = iddates.check(ASK, "It expires on 3 April 2030.", DOCS, [], [])
    assert "10 June 2031" in reply and files == ["Rohan_Passport.pdf"]


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        (ASK, "Rohan's passport expires on June 10, 2031."),
        ("When was Rohan's passport issued?", "It was issued on 11 June 2021."),
        ("When does Rohan's visa expire?", "It expires on 21 September 2028."),
        ("When does Rohan's H1B approval expire?", "It expires on 21 September 2028."),
        ("When should Rohan renew his passport?", "Six months before, by 10 December 2030."),
        ("Which expires first, Rohan's passport or visa?", "The visa, on 21 September 2028."),
        ("What is Rohan's passport number?", "Z1234567"),
    ],
)
def test_right_answers_stand(question, answer):
    assert iddates.check(question, answer, DOCS, BARE, []) is None


def test_a_passport_date_printed_on_a_visa_or_a_note_counts():
    answer = "It expires on 9 March 2032."
    visa = {"/d/Rohan_Visa.pdf": VISA + "PP EXP 09MAR2032\n"}
    note = {"/d/Reminders.txt": "Renew passports\nRohan 9 March 2032\n"}
    typed = [{"subject": "Rohan", "predicate": "passport expiry", "object": "9 March 2032"}]
    assert iddates.check(ASK, answer, visa, [], []) is None
    assert iddates.check(ASK, answer, note, [], []) is None
    assert iddates.check(ASK, answer, {}, typed, []) is None


def test_a_visa_date_from_an_approval_notice_says_so():
    reply, files, note = iddates.check(
        "When does Rohan's visa expire?", "On 21 September 2028.", without("Visa"), [], []
    )
    assert "2028" in reply and files == ["Rohan_I797.pdf"] and "not a visa" in note


def test_saved_dates_say_which_document_they_are_from():
    field = [ExtractedField("date of expiry", "2031-06-10")]
    labels = {
        kind: review._named_for_policy(kind, field)[0].predicate
        for kind in ("passport", "visa", "licence", "approval")
    }
    assert labels == {
        "passport": "passport date of expiry",
        "visa": "visa date of expiry",
        "licence": "driver's licence date of expiry",
        "approval": "approval notice date of expiry",
    }


def test_older_saved_dates_are_relabelled(tmp_path):
    from cogdex.db.connection import Database

    with Database(tmp_path / "t.db", embedding_dim=8) as conn:
        conn.execute("INSERT INTO reviews (path, kind, subject, status, fields) VALUES ('/d/v.pdf','visa','Rohan','confirmed','[]')")
        for source in ("doc:/d/v.pdf", None):
            conn.execute(
                "INSERT INTO facts (subject, predicate, object, confidence, source_msg_id) VALUES ('Rohan','date of expiry','2028-09-21',1,?)",
                (source,),
            )
        migrate_expiry_labels(conn)
        migrate_expiry_labels(conn)
        labels = [row[0] for row in conn.execute("SELECT predicate FROM facts ORDER BY id")]
    assert labels == ["visa date of expiry", "date of expiry"]


def test_every_document_keeps_its_date_when_saved_under_one_name(tmp_path):
    from cogdex.db.connection import Database
    from cogdex.memory.episodic import EpisodicMemory

    with Database(tmp_path / "t.db", embedding_dim=8) as conn:
        for path in ("/d/Rohan_Passport.pdf", "/d/Rohan_I797.pdf", "/d/Rohan_Visa.pdf"):
            found = review.upsert_from_text(conn, path, DOCS[path])
            review.confirm(conn, found.id, "Rohan", list(found.fields))
        saved = {f["predicate"]: f["object"] for f in EpisodicMemory(conn).recall(subject="Rohan")}
    assert saved["passport date of expiry"] == "2031-06-10"
    assert saved["approval notice date of expiry"] == "2028-09-21"
    assert saved["visa date of expiry"] == "2028-09-21"
