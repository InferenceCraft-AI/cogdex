from pathlib import Path

from cogdex.agent import Agent
from cogdex.birthdays import answer, lists_birthdays
from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.mrz import prepend_summary


def test_a_list_of_birthdays_is_not_one_persons_birthday() -> None:
    assert lists_birthdays("give me all the birthdays that you know")
    assert lists_birthdays("give me all the bithdays that you know")
    assert lists_birthdays("show me everyone's birthday")
    assert not lists_birthdays("When is Maya's birthday?")
    assert not lists_birthdays("What is Maya's date of birth?")


def test_each_passport_contributes_one_row() -> None:
    documents = {
        "/x/Maya_Passport.pdf": (
            "PASSPORT DETAILS\nFull name: MAYA RIVERA\nDate of birth: 1988-05-02\n\n"
        ),
        "/x/Sam_Passport.pdf": (
            "PASSPORT DETAILS\nFull name: SAM RIVERA\nDate of birth: 1986-11-19\n\n"
        ),
        "/x/Ava_Passport.pdf": (
            "PASSPORT DETAILS\nFull name: AVA RIVERA\nDate of birth: 2019-04-22\n\n"
        ),
        "/x/Sam_Visa.pdf": "VISA\nGiven Name  SAM\nSurname  RIVERA\nBirth Date  19NOV1986\n",
    }
    reply, files = answer(
        documents,
        facts=[{"subject": "Ava Rivera", "predicate": "date of birth", "object": "2019-04-22"}],
    )
    assert "Maya Rivera" in reply
    assert "Sam Rivera" in reply
    assert "Ava Rivera" in reply
    assert reply.count("22 April 2019") == 1
    assert files == ["Ava_Passport.pdf", "Maya_Passport.pdf", "Sam_Passport.pdf"]


def test_a_notice_with_the_same_person_does_not_add_a_second_birthday() -> None:
    documents = {
        "/x/Sam_Passport.pdf": (
            "PASSPORT DETAILS\nFull name: SAM LUIS RIVERA\nDate of birth: 1986-11-19\n\n"
        ),
        "/x/Sam_Rivera_I797.pdf": "16. Date of Birth\n11/19/1986\n",
    }
    reply, files = answer(documents)
    assert reply.count("Sam") == 1
    assert "19 November 1986" in reply
    assert files == ["Sam_Passport.pdf"]


def test_a_real_passport_mrz_is_read() -> None:
    text = prepend_summary(Path("evals/documents/Maya_Passport.txt").read_text())
    reply, files = answer({"/x/Maya_Passport.txt": text})
    assert "2 May 1988" in reply
    assert "Maya Rivera" in reply
    assert files == ["Maya_Passport.txt"]


def test_ask_lists_birthdays_without_the_model(tmp_path, monkeypatch) -> None:
    conn = Database(tmp_path / "agent.db", embedding_dim=Settings().embedding_dim).__enter__()
    agent = Agent(conn, Settings())
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        "/x/Maya_Passport.txt": "PASSPORT DETAILS\nFull name: MAYA RIVERA\nDate of birth: 1988-05-02\n\n"
    }
    agent.semantic.chunks_for = lambda *_a, **_k: []  # type: ignore[method-assign]
    monkeypatch.setattr(
        agent.inference, "generate", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("model"))
    )
    result = agent.ask("give me all the birthdays that you know")
    assert "2 May 1988" in result["answer"]
    assert result["citations"] == ["Maya_Passport.txt"]


def test_birthdays_in_the_plural_ask_for_the_list() -> None:
    """ "Tell me birthdays you know" went to the model, which left people out."""
    for question in ("Tell me birthdays you know", "what birthdays do you have?", "Birthdays?", "which birthdays are saved"):
        assert lists_birthdays(question), question
    for question in ("birthdays in May", "Maya and Leo's birthdays", "whose birthday is next?", "my kids birthdays"):
        assert not lists_birthdays(question), question


def test_the_date_a_visa_starts_is_not_a_birthday() -> None:
    visa = "VISA\nGiven Name: LEO\nSurname: RIVERA\nBirth Date: {}\nValid from: 01 OCT 2025\n"
    reply, _ = answer({"/x/07_H1B_Visa_Leo.txt": visa.format("15JUL1991")})
    assert "| Leo Rivera | 15 July 1991 |" in reply
    # Unreadable, it is left out. It is not filled in from the line below.
    reply, files = answer({"/x/07_H1B_Visa_Leo.txt": visa.format("smudged")})
    assert files == [] and "2025" not in reply
    reply, files = answer({"/x/Scan.txt": "Date of birth\nDate of expiry\n14 MAR 2020\n"})
    assert files == []


def test_one_row_for_a_person_with_several_documents() -> None:
    reply, _ = answer({
        "/x/09_Birth_Certificate_Ava.txt": "BIRTH CERTIFICATE\nDate of birth: 22 April 2019\n",
        "/x/14_State_ID.txt": "STATE ID\nName: Ava Grace Rivera\nDate of birth: 2019-04-22\n",
        "/x/Ava_Licence.txt": "Full name: Ava Grace Rivera\nDOB 04/22/2019\n",
    })
    assert reply.count("2019") == 1
    assert "| Ava Grace Rivera | 22 April 2019 |" in reply


def test_twins_each_get_a_row_and_a_pet_gets_none() -> None:
    reply, _ = answer({
        "/x/a.txt": "Full name: Ana Luis Rivera\nDate of birth: 2015-02-04\n",
        "/x/b.txt": "Full name: Eva Luis Rivera\nDate of birth: 2015-02-04\n",
        "/x/Biscuit.txt": "RABIES CERTIFICATE\nName: Biscuit\nDOB: 03/01/2021\n",
    })
    assert "Ana Luis Rivera" in reply and "Eva Luis Rivera" in reply
    assert "Biscuit" not in reply
