import pytest
from datetime import UTC, date, datetime, timedelta, timezone

from cogdex.agent import (
    _memory_fact_answer,
    _without_opener,
    about_the_same_person,
    meaning_reply,
    MEMORY_CITATION,
    NOT_FOUND_REPLY,
    Agent,
    cite,
    clock_reply,
    expand_abbreviations,
    is_chitchat,
)
from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.memory.episodic import Fact
from cogdex.memory.semantic import number_from_another_document, wrong_field_number


def _agent(tmp_path, chunks):
    conn = Database(tmp_path / "agent.db", embedding_dim=Settings().embedding_dim).__enter__()
    agent = Agent(conn, Settings())
    agent.semantic.search = lambda _question: chunks  # type: ignore[method-assign]
    return agent


DYLAN = {
    "content": "PASSPORT DETAILS\nFull name: DYLAN WALTER HAYES\nPassport number: P2468135",
    "source_path": "/x/Dylan_Passport.pdf",
}
KEVIN = {
    "content": "Name of Spouse\nDYLAN WALTER HAYES\nPassport number: N1234567",
    "source_path": "/x/Kevin_Passport.pdf",
}


def test_cite_picks_the_document_holding_the_value() -> None:
    """The spouse field makes Kevin's page look relevant to a Dylan question."""
    assert cite("Dylan's passport number is P2468135.", [KEVIN, DYLAN]) == [
        "Dylan_Passport.pdf"
    ]


def test_cite_ignores_a_document_that_merely_mentions_the_name() -> None:
    assert "Kevin_Passport.pdf" not in cite("It is P2468135.", [KEVIN, DYLAN])


def test_cite_tolerates_identifiers_split_by_ocr() -> None:
    chunk = {"content": "Passport No.\nN 1234567", "source_path": "/x/Kevin_Passport.pdf"}
    assert cite("Her passport number is N1234567.", [chunk]) == ["Kevin_Passport.pdf"]


def test_cite_uses_the_filename_when_the_answer_has_no_identifier() -> None:
    """An age carries no identifier, but the answer still names the holder."""
    assert cite("Kevin is 36 years old.", [KEVIN, DYLAN]) == ["Kevin_Passport.pdf"]


def test_cite_stays_silent_on_small_talk() -> None:
    """A greeting draws on no document, so it must not be pinned to one."""
    assert cite("Hello! Ask me anything about your indexed files.", [KEVIN, DYLAN]) == []


def test_is_chitchat_matches_greetings_only() -> None:
    assert is_chitchat("Hello")
    assert is_chitchat("  hi!  ")
    assert is_chitchat("thanks")
    assert is_chitchat("who are you?")
    assert not is_chitchat("whats Kevin passport number")
    assert not is_chitchat("hello, what is my passport number")


def test_ask_answers_hello_without_calling_the_model(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [KEVIN])

    def boom(*_args, **_kwargs):
        raise AssertionError("greetings must not go through the model")

    monkeypatch.setattr(agent.inference, "generate", boom)
    monkeypatch.setattr(agent.semantic, "search", boom)

    result = agent.ask("Hello")
    assert "Cogdex" in result["answer"]
    assert "I do not know" not in result["answer"]
    assert result["citations"] == []
    assert result["sources"] == []


def test_how_are_you_mid_conversation_gets_a_friendly_reply(tmp_path, monkeypatch) -> None:
    """The model once answered "I am functioning within normal parameters"."""
    agent = _agent(tmp_path, [KEVIN])

    def boom(*_args, **_kwargs):
        raise AssertionError("small talk must not go through the model")

    monkeypatch.setattr(agent.inference, "generate", boom)
    history = [
        {"role": "user", "content": "Hey"},
        {"role": "assistant", "content": agent.ask("Hey")["answer"]},
    ]

    for message in [
        "How are you",
        "how are you doing today?",
        "what's up",
        "how's it going",
        "how is your day ?",
        "How's your day",
    ]:
        answer = agent.ask(message, history=history)["answer"]
        assert answer.startswith("I'm doing well"), message
    assert agent.ask("hello", history=history)["answer"] == "Hi again! What can I look up for you?"
    assert agent.ask("thanks!", history=history)["answer"].startswith("You're welcome")


def test_time_and_date_come_from_the_clock() -> None:
    now = datetime(2026, 9, 27, 16, 4, tzinfo=timezone(timedelta(hours=-5), "CDT"))

    for question in ["what time is it now ?", "What's the time", "time?", "current time"]:
        assert clock_reply(question, now) == "It's 4:04 PM CDT on Sunday, 27 September 2026.", question
    for question in ["what's the date today", "what day is it", "today's date", "what is today"]:
        assert clock_reply(question, now) == "Today is Sunday, 27 September 2026.", question


def test_clock_leaves_date_questions_about_records_to_the_documents() -> None:
    now = datetime(2026, 9, 27, 16, 4, tzinfo=UTC)
    assert clock_reply("what date does my visa expire", now) is None
    assert clock_reply("what time is my flight", now) is None
    assert clock_reply("what is today's date on my I-797", now) is None


def test_ask_answers_the_time_without_calling_the_model(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [KEVIN])

    def boom(*_args, **_kwargs):
        raise AssertionError("the model has no clock")

    monkeypatch.setattr(agent.inference, "generate", boom)
    assert agent.ask("what time is it now ?")["answer"].startswith("It's ")


def test_small_talk_does_not_swallow_real_questions() -> None:
    assert not is_chitchat("how are you storing my files")
    assert not is_chitchat("hey what's my insurance number")
    assert not is_chitchat("thanks, now show my visa expiry")


def test_ask_passes_history_so_follow_ups_keep_context(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [KEVIN])
    seen: dict = {}

    def capture(prompt, **kwargs):
        seen["prompt"] = prompt
        seen["history"] = kwargs.get("history")
        return "warmer draft"

    monkeypatch.setattr(agent.inference, "generate", capture)

    history = [
        {"role": "user", "content": "compose an email to support"},
        {"role": "assistant", "content": "Subject: Warranty claim"},
    ]
    result = agent.ask("change the tone", history=history)

    assert result["answer"] == "warmer draft"
    assert seen["history"] == history


def test_prompt_says_no_documents_when_retrieval_is_empty(tmp_path) -> None:
    agent = _agent(tmp_path, [])
    prompt, chunks, _ = agent.build_prompt(
        "help compose an email for a broken water bottle to support"
    )
    assert "(no relevant documents)" in prompt
    assert chunks == []


def test_ask_uses_prior_user_message_for_retrieval(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [KEVIN])
    queries: list[str] = []

    def capture_search(query: str):
        queries.append(query)
        return [KEVIN]

    monkeypatch.setattr(agent.semantic, "search", capture_search)
    monkeypatch.setattr(agent.inference, "generate", lambda *_a, **_k: "ok")

    agent.ask(
        "change the tone",
        history=[
            {"role": "user", "content": "compose an email about a cracked bottle"},
            {"role": "assistant", "content": "draft"},
        ],
    )

    assert "cracked bottle" in queries[0]
    assert "change the tone" in queries[0]


def test_cite_prefers_the_closest_filename_over_a_shared_word() -> None:
    """'passport' alone must not cite every passport in the context."""
    felix = {"content": "expiry 23 December 2026", "source_path": "/x/Felix_Passport.pdf"}
    ssn = {"content": "social security", "source_path": "/x/Felix_SSN.pdf"}
    assert cite("Felix's passport expires in December 2026.", [ssn, felix, DYLAN]) == [
        "Felix_Passport.pdf"
    ]


def test_cite_can_name_several_documents() -> None:
    both = cite("P2468135 and N1234567 are the numbers.", [DYLAN, KEVIN])
    assert both == ["Dylan_Passport.pdf", "Kevin_Passport.pdf"]


def test_cite_without_retrieval_returns_nothing() -> None:
    assert cite("It is P2468135.", []) == []


def test_cite_stays_silent_when_the_model_could_not_answer() -> None:
    """Naming a file behind 'I do not know' implies it held the answer."""
    assert cite("I do not know.", [KEVIN, DYLAN]) == []
    assert cite("That is not in the context.", [DYLAN]) == []
    assert cite(NOT_FOUND_REPLY, [KEVIN, DYLAN]) == []


def test_bare_i_do_not_know_becomes_a_helpful_reply(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [DYLAN])
    monkeypatch.setattr(agent.inference, "generate", lambda *_a, **_k: "I do not know.")

    result = agent.ask("What is Maya's blood group?")
    assert result["answer"] == NOT_FOUND_REPLY
    assert result["citations"] == []


def test_answer_from_a_saved_memory_cites_memory_not_a_file(tmp_path, monkeypatch) -> None:
    """A manual entry was credited to the passport whose filename shares the name."""
    passport = {
        "content": "PASSPORT DETAILS\nFull name: KEVIN\nPassport number: N1234567",
        "source_path": "/x/Kevin_Passport.pdf",
    }
    agent = _agent(tmp_path, [passport])
    agent.episodic.remember(Fact("Kevin", "fav color", "Orange"))
    monkeypatch.setattr(
        agent.inference, "generate", lambda *_a, **_k: "Kevin's favorite color is Orange."
    )

    assert agent.ask("whats kevins fav color?")["citations"] == [MEMORY_CITATION]


def test_memory_only_person_is_not_rejected_as_unknown(tmp_path, monkeypatch) -> None:
    """Kevin exists in Memory with an SSN, but not as a document name."""
    maya = {
        "content": "PASSPORT DETAILS\nFull name: MAYA RIVERA\nGiven names: MAYA\n",
        "source_path": "/x/Maya_Passport.pdf",
    }
    agent = _agent(tmp_path, [maya])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        maya["source_path"]: maya["content"]
    }
    agent.episodic.remember(Fact("Kevin", "ssn", "987-65-4320"))
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: "Kevin's SSN is 987-65-4320.",
    )
    result = agent.ask("whats Kevins ssn ?")
    assert "don't know who" not in result["answer"].lower()
    assert "987-65-4320" in result["answer"]
    assert result["citations"] == [MEMORY_CITATION]


def test_memory_answer_survives_prior_not_found_in_same_chat(tmp_path, monkeypatch) -> None:
    """Re-asking in a session that already said not-found must still use Memory."""
    maya = {
        "content": "PASSPORT DETAILS\nFull name: MAYA RIVERA\nGiven names: MAYA\n",
        "source_path": "/x/Maya_Passport.pdf",
    }
    agent = _agent(tmp_path, [maya])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        maya["source_path"]: maya["content"]
    }
    agent.episodic.remember(Fact("Kevin", "ssn", "987-65-4320"))
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: "I couldn't find that in your indexed documents.",
    )
    result = agent.ask(
        "whats kevins ssn ?",
        history=[
            {"role": "user", "content": "whats Kevins ssn ?"},
            {"role": "assistant", "content": "I don't know who Kevins is."},
        ],
    )
    assert "987-65-4320" in result["answer"]
    assert result["citations"] == [MEMORY_CITATION]


def test_yes_after_jevins_clarify_uses_kevin_memory(tmp_path, monkeypatch) -> None:
    """'jevins' clarifies to Kevin; yes must rewrite and answer from Memory."""
    maya = {
        "content": "SOCIAL SECURITY\nName: Maya Elena Rivera\nNumber: ***-**-4418\n",
        "source_path": "/x/Social_Security_Card_Maya.txt",
    }
    agent = _agent(tmp_path, [maya])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        maya["source_path"]: maya["content"]
    }
    agent.episodic.remember(Fact("Kevin", "ssn", "987-65-4320"))
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: "***-**-2134***",
    )
    result = agent.ask(
        "yes",
        history=[
            {"role": "user", "content": "What's jevins SSN ?"},
            {"role": "assistant", "content": "Did you mean Kevin?"},
        ],
    )
    assert "987-65-4320" in result["answer"]
    assert "Did you mean" not in result["answer"]
    assert result["citations"] == [MEMORY_CITATION]


def test_value_also_in_a_document_still_cites_the_document(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [DYLAN])
    agent.semantic.document_texts = lambda: {DYLAN["source_path"]: DYLAN["content"]}  # type: ignore[method-assign]
    agent.semantic.chunks_for = lambda _paths, limit=12: [DYLAN]  # type: ignore[method-assign]
    agent.episodic.remember(Fact("Dylan", "passport number", "P2468135"))
    monkeypatch.setattr(agent.inference, "generate", lambda *_a, **_k: "It is P2468135.")

    assert agent.ask("dylan passport number")["citations"] == ["Dylan_Passport.pdf"]


def test_ask_reads_a_saved_passport_number_without_the_model(tmp_path, monkeypatch) -> None:
    dylan = {
        "content": "PASSPORT\nFull name: DYLAN WALTER HAYES\nPassport number: P2468135\n",
        "source_path": "/x/Dylan_Passport.pdf",
    }
    agent = _agent(tmp_path, [dylan])
    agent.semantic.document_texts = lambda: {dylan["source_path"]: dylan["content"]}  # type: ignore[method-assign]
    agent.semantic.chunks_for = lambda _paths, limit=12: [dylan]  # type: ignore[method-assign]
    agent.episodic.remember(Fact("Dylan Walter Hayes", "passport number", "P2468135"))

    def boom(*_args, **_kwargs):
        raise AssertionError("a saved identifier must not go through the model")

    monkeypatch.setattr(agent.inference, "generate", boom)
    monkeypatch.setattr(agent.semantic, "search", boom)
    result = agent.ask("Whats Dylan's passport number")
    assert "P2468135" in result["answer"]
    assert result["citations"] == ["Dylan_Passport.pdf"]


def test_ask_does_not_give_a_childs_passport_for_the_parent(tmp_path, monkeypatch) -> None:
    """Asked for Dylan, the model answered with his son Felix Dylan's number."""
    felix = {
        "content": "PASSPORT\nFull name: FELIX DYLAN\nGiven names: FELIX\nPassport number: K1357924\n",
        "source_path": "/x/Felix_Passport.pdf",
    }
    dylan = {
        "content": "PASSPORT\nFull name: DYLAN WALTER HAYES\nGiven names: DYLAN\nPassport number: P2468135\n",
        "source_path": "/x/Dylan_Passport.pdf",
    }
    agent = _agent(tmp_path, [felix, dylan])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        felix["source_path"]: felix["content"],
        dylan["source_path"]: dylan["content"],
    }
    agent.episodic.remember(Fact("Dylan Walter Hayes", "passport number", "P2468135"))
    agent.episodic.remember(Fact("Felix Dylan", "passport number", "K1357924"))
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: "Felix Dylan's passport number is K1357924.",
    )
    result = agent.ask("Whats Dylan's passport number")
    assert "P2468135" in result["answer"]
    assert "K1357924" not in result["answer"]


def test_memory_prefers_the_person_over_a_child_with_their_name_as_surname(
    tmp_path, monkeypatch
) -> None:
    """Asked for Dylan's passport, Memory gave his son Felix Dylan's number instead."""
    agent = _agent(tmp_path, [DYLAN])
    agent.episodic.remember(Fact("Dylan Walter Hayes", "passport number", "P2468135"))
    agent.episodic.remember(Fact("Felix Dylan", "passport number", "K1357924"))
    monkeypatch.setattr(agent.inference, "generate", lambda *_a, **_k: "It is P2468135.")

    result = agent.ask("what is dylan's passport number?")
    assert "P2468135" in result["answer"]
    assert "K1357924" not in result["answer"]


def test_a_draft_that_says_dont_know_is_left_alone(tmp_path, monkeypatch) -> None:
    draft = "Hi Sam, I don't know if I can make Friday. Can we move it?"
    agent = _agent(tmp_path, [])
    monkeypatch.setattr(agent.inference, "generate", lambda *_a, **_k: draft)

    assert agent.ask("write a note to Sam moving Friday")["answer"] == draft


def test_prompt_tolerates_missing_source(tmp_path) -> None:
    agent = _agent(tmp_path, [{"content": "orphan chunk", "source_path": None}])
    prompt, _, _ = agent.build_prompt("anything")
    assert '<document source="unknown source">' in prompt


def test_each_block_is_closed_with_its_own_source(tmp_path) -> None:
    """Each chunk is a self-contained <document source=…>…</document> block."""
    agent = _agent(
        tmp_path,
        [
            {"content": "Passport number: P2468135", "source_path": "/x/Dylan_Passport.pdf"},
            {"content": "Passport number: N1234567", "source_path": "/x/Kevin_Passport.pdf"},
        ],
    )
    prompt, _, _ = agent.build_prompt("passport numbers")

    assert (
        '<document source="Dylan_Passport.pdf">\nPassport number: P2468135\n'
        "</document>"
    ) in prompt
    assert (
        '<document source="Kevin_Passport.pdf">\nPassport number: N1234567\n'
        "</document>"
    ) in prompt
    assert '</document source=' not in prompt


def test_prompt_hands_the_model_a_precomputed_age(tmp_path) -> None:
    agent = _agent(
        tmp_path,
        [{"content": "Date of Birth 05/09/1985", "source_path": "/x/Dylan_Passport.pdf"}],
    )
    prompt, _, _ = agent.build_prompt("how old is Dylan?", today=date(2026, 8, 2))
    assert "TODAY: Sunday, 02 August 2026" in prompt
    assert "DATE REFERENCE" in prompt
    assert "40 years old" in prompt


def test_prompt_defaults_today_to_local_date(tmp_path) -> None:
    agent = _agent(tmp_path, [{"content": "x", "source_path": "/x/a.pdf"}])
    prompt, _, _ = agent.build_prompt("anything")
    assert f"TODAY: {datetime.now().astimezone().date():%A, %d %B %Y}" in prompt


def test_prompt_omits_date_block_when_context_has_no_dates(tmp_path) -> None:
    agent = _agent(tmp_path, [{"content": "Passport No N1234567", "source_path": "/x/a.pdf"}])
    prompt, _, _ = agent.build_prompt("anything")
    assert "DATE REFERENCE" not in prompt


AVA_PASSPORT = {
    "content": "PASSPORT DETAILS\nGiven names: AVA\nSurname: RIVERA\nPassport number: C90215573",
    "source_path": "/x/Ava_Passport.pdf",
}
LEO_VISA = {
    "content": "VISA\nSurname  FERNANDES\nGiven Name  LEO\nControl Number  20251345678901",
    "source_path": "/x/Leo_H1B_Visa.pdf",
}


MAYA_GLASSES = {
    "content": (
        "LABEL: 78 Glasses Prescription Maya\nKIND: vision_prescription\n"
        "EYEGLASS PRESCRIPTION\nPatient: Maya Elena Rivera\n"
        "OD: -1.25\nOS: -1.50\nPD: 62\n"
    ),
    "source_path": "/x/78_Glasses_Prescription_Maya.txt",
}


def test_ask_does_not_answer_may_as_maya(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [MAYA_GLASSES])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        MAYA_GLASSES["source_path"]: MAYA_GLASSES["content"]
    }
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("must clarify first")),
    )
    result = agent.ask("get me May eye prescription")
    assert "Did you mean Maya?" in result["answer"]
    assert result["citations"] == []
    assert result["sources"] == []
    assert "-1.25" not in result["answer"]


def test_ask_accepts_maya_after_clarifying_may(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [MAYA_GLASSES])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        MAYA_GLASSES["source_path"]: MAYA_GLASSES["content"]
    }
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: "OD -1.25, OS -1.50, PD 62",
    )
    result = agent.ask(
        "Maya",
        history=[
            {"role": "user", "content": "get me May eye prescription"},
            {"role": "assistant", "content": "Did you mean Maya?"},
        ],
    )
    assert "-1.25" in result["answer"]
    assert result["sources"] or result["citations"]


def test_ask_accepts_yes_after_clarifying_may(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [MAYA_GLASSES])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        MAYA_GLASSES["source_path"]: MAYA_GLASSES["content"]
    }
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: "OD -1.25, OS -1.50, PD 62",
    )
    result = agent.ask(
        "yes",
        history=[
            {"role": "user", "content": "get me May eye prescription"},
            {"role": "assistant", "content": "Did you mean Maya?"},
        ],
    )
    assert "-1.25" in result["answer"]
    assert result["sources"] or result["citations"]


def test_ask_what_after_clarify_does_not_loop(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [MAYA_GLASSES])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        MAYA_GLASSES["source_path"]: MAYA_GLASSES["content"]
    }
    seen: list[str] = []

    def _search(query: str):
        seen.append(query)
        return [MAYA_GLASSES]

    agent.semantic.search = _search  # type: ignore[method-assign]
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: "I couldn't find that in your indexed documents.",
    )
    result = agent.ask(
        "what",
        history=[
            {"role": "user", "content": "get me May eye prescription"},
            {"role": "assistant", "content": "Did you mean Maya?"},
        ],
    )
    assert seen == ["what"]
    assert "Did you mean Maya?" not in result["answer"]
    assert "-1.25" not in result["answer"]
    assert result["citations"] == []


def test_ask_recovers_an_eye_prescription_when_the_model_says_not_found(
    tmp_path, monkeypatch
) -> None:
    agent = _agent(tmp_path, [MAYA_GLASSES])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        MAYA_GLASSES["source_path"]: MAYA_GLASSES["content"]
    }
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: "Maya's eye prescription is not found in your indexed documents.",
    )
    result = agent.ask("get me Maya eye prescription")
    assert "-1.25" in result["answer"]
    assert result["citations"] == ["78_Glasses_Prescription_Maya.txt"]


def test_someone_elses_passport_number_is_not_given_out(tmp_path, monkeypatch) -> None:
    """Asked for Leo's passport with none on file, the model read out Ava's."""
    agent = _agent(tmp_path, [AVA_PASSPORT, LEO_VISA])
    monkeypatch.setattr(agent.semantic, "_by_identity", lambda _q, _limit: [LEO_VISA])
    monkeypatch.setattr(
        agent.inference, "generate", lambda *_a, **_k: "Leo's passport number is C90215573."
    )

    result = agent.ask("What is Leo's passport number?")
    assert result["answer"] == NOT_FOUND_REPLY
    assert result["citations"] == []


MAYA_PASSPORT = {
    "content": "PASSPORT\nGiven names: MAYA\nPassport No. A47291836\nDate of birth  02 MAY 1988",
    "source_path": "/x/Maya_Passport.txt",
}
W2 = {
    "content": "Employee  Sam Rivera\nBox 3  Social security wages  $92,400.00\n",
    "source_path": "/x/Sam_W2.txt",
}


def test_an_account_number_keeps_its_label_when_the_bank_name_is_above_it() -> None:
    statement = {
        "content": "HARBOR BANK\nChecking account statement\nAccount number  4402188336\n",
        "source_path": "/x/Checking_Statement.txt",
    }
    assert not wrong_field_number(
        "What is our Harbor Bank checking account number?",
        "The checking account number is 4402188336.",
        [statement],
    )


def test_cite_does_not_treat_a_filename_as_a_copied_line() -> None:
    passport = {
        "content": "PASSPORT\nPlace of birth  TEXAS, U.S.A.\n",
        "source_path": "/x/Ava_Passport.txt",
    }
    birth = {
        "content": "CERTIFICATE OF BIRTH\nPlace of birth  Riverside General Hospital\n",
        "source_path": "/x/Ava_Birth_Certificate.txt",
    }
    answer = (
        "Ava was born in Riverside General Hospital.\n"
        "| Ava_Birth_Certificate.txt | Place of birth | Riverside General Hospital |\n"
        "| Ava_Passport.txt | Place of birth | TEXAS, U.S.A. |"
    )
    chopped = {
        "content": "Place of birt",
        "source_path": "/x/Ava_Passport.txt",
    }
    assert cite(answer, [chopped, birth]) == ["Ava_Birth_Certificate.txt"]
    assert cite(answer, [passport, birth]) == ["Ava_Birth_Certificate.txt"]


def test_cite_finds_a_name_that_only_one_document_prints() -> None:
    card = {
        "content": "Teacher  Ms. Helen Cho\n",
        "source_path": "/x/Ava_Report_Card.txt",
    }
    clinic = {
        "content": "Pediatrician  Dr. Lena Okafor\n",
        "source_path": "/x/Ava_Vaccination_Record.txt",
    }
    assert cite("Ms. Helen Cho", [card, clinic]) == ["Ava_Report_Card.txt"]


def test_cite_finds_a_line_the_answer_repeats() -> None:
    card = {
        "content": "Student  Ava Grace Rivera\nGrade  2nd grade\nTeacher  Ms. Helen Cho\n",
        "source_path": "/x/Ava_Report_Card.txt",
    }
    assert cite("Grade  2nd grade", [card]) == ["Ava_Report_Card.txt"]


def test_a_passport_number_is_not_a_social_security_number() -> None:
    assert wrong_field_number(
        "What is Maya's Social Security number?",
        "Social Security number: A47291836",
        [MAYA_PASSPORT, W2],
    )
    assert not wrong_field_number(
        "What is Maya's passport number?",
        "Maya's passport number is A47291836.",
        [MAYA_PASSPORT],
    )


LEO_LICENCE = {
    "content": "TEXAS\nDRIVER LICENSE\n4d. DL: 41827365\n4b. Exp: 09/11/2028\nRIVERA\nLEO JAMES",
    "source_path": "/x/LeoJames_Rivera_DriversLicence.pdf",
}
LEO_VISA_PAGE = {
    "content": "VISA\nSurname\nRIVERA\nGiven Name\nLEO JAMES\nPassport Number\nC90215573",
    "source_path": "/x/Leo2028-H1B-Visa.pdf",
}


def test_dl_is_spelled_out() -> None:
    assert expand_abbreviations("what is Leo's DL ?") == "what is Leo's driver's licence number ?"
    assert expand_abbreviations("when does Leo's DL expire?") == "when does Leo's driver's licence expire?"
    assert expand_abbreviations("give D.L. number") == "give driver's licence number"
    assert expand_abbreviations("download the handle") == "download the handle"


def test_a_passport_number_is_not_a_licence_number() -> None:
    chunks = [LEO_VISA_PAGE, LEO_LICENCE]
    assert number_from_another_document(
        "give driver's licence number?", "DL Number: C90215573", chunks
    )
    assert not number_from_another_document(
        "give driver's licence number?", "DL Number: 41827365", chunks
    )
    assert not number_from_another_document(
        "what is Leo's passport number?", "C90215573", chunks
    )


def test_a_visa_control_number_is_not_a_passport_number() -> None:
    visa = {
        "content": "VISA\nControl Number  20251345678901\nSurname  FERNANDES\nGiven Name  LEO\n",
        "source_path": "/x/Leo_H1B_Visa.txt",
    }
    question = "What is Leo's passport number?"
    assert number_from_another_document(question, "It is 20251345678901.", [visa])
    labelled = {**visa, "content": visa["content"] + "Passport Number\nC90215573\n"}
    assert not number_from_another_document(question, "It is C90215573.", [labelled])
    assert number_from_another_document(question, "It is 20251345678901.", [labelled])


def test_cite_finds_short_values() -> None:
    car = {"content": "Plate  RVR 4418\n", "source_path": "/x/Vehicle_Registration.txt"}
    school = {"content": "Grade  2nd grade\n", "source_path": "/x/Ava_Report_Card.txt"}
    assert cite("The license plate is RVR 4418.", [school, car]) == ["Vehicle_Registration.txt"]
    assert cite("Ava is in 2nd grade.", [car, school]) == ["Ava_Report_Card.txt"]


def test_ask_my_passport_asks_whose_when_several_exist(tmp_path, monkeypatch) -> None:
    maya = {
        "content": "PASSPORT\nFull name: MAYA ELENA RIVERA\nGiven names: MAYA\nPassport number: A47291836\nDate of expiry: 2027-03-14\n",
        "source_path": "/x/Maya_Passport.pdf",
    }
    ava = {
        "content": "PASSPORT\nFull name: AVA GRACE RIVERA\nGiven names: AVA\nPassport number: C90215573\n",
        "source_path": "/x/Ava_Passport.pdf",
    }
    agent = _agent(tmp_path, [maya, ava])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        maya["source_path"]: maya["content"],
        ava["source_path"]: ava["content"],
    }
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("model should not run yet")),
    )
    result = agent.ask("When does my passport expire?")
    assert result["answer"].startswith("Whose passport")
    assert "Maya" in result["answer"] and "Ava" in result["answer"]
    assert result["citations"] == []

    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: "Maya's passport expires on 14 March 2027.",
    )
    follow = agent.ask(
        "Maya",
        history=[
            {"role": "user", "content": "When does my passport expire?"},
            {"role": "assistant", "content": result["answer"]},
        ],
    )
    assert "Maya" in follow["answer"]
    assert follow["citations"] == ["Maya_Passport.pdf"]

    again = agent.ask(
        "me",
        history=[
            {"role": "user", "content": "When does my passport expire?"},
            {"role": "assistant", "content": result["answer"]},
        ],
    )
    assert again["answer"] == result["answer"]
    assert again["citations"] == []


def test_ask_refuses_a_passport_number_given_as_a_licence_number(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [LEO_VISA_PAGE, LEO_LICENCE])
    monkeypatch.setattr(
        agent.inference, "generate", lambda *_a, **_k: "DL Number: C90215573"
    )

    result = agent.ask(
        "give DL number?",
        history=[
            {"role": "user", "content": "what is Leo's DL ?"},
            {"role": "assistant", "content": "Leo's driver's licence is from Texas."},
        ],
    )
    assert result["answer"] == NOT_FOUND_REPLY
    assert result["citations"] == []


def test_ask_refuses_a_relabelled_passport_number(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [MAYA_PASSPORT, W2])
    monkeypatch.setattr(
        agent.inference, "generate", lambda *_a, **_k: "Social Security number: A47291836"
    )

    result = agent.ask("What is Maya's Social Security number?")
    assert result["answer"] == NOT_FOUND_REPLY
    assert result["citations"] == []


def test_the_named_persons_own_id_still_answers(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [AVA_PASSPORT, LEO_VISA])
    monkeypatch.setattr(agent.semantic, "_by_identity", lambda _q, _limit: [AVA_PASSPORT])
    monkeypatch.setattr(
        agent.inference, "generate", lambda *_a, **_k: "Ava's passport number is C90215573."
    )

    assert agent.ask("What is Ava's passport number?")["citations"] == ["Ava_Passport.pdf"]


def test_cite_finds_an_identifier_printed_after_its_label() -> None:
    """Removing spaces glued "DL 41827365" into one token that matched nothing."""
    licence = {"content": "TEXAS\nDL 41827365\nClass C", "source_path": "/x/Leo_Licence.pdf"}
    assert cite("DL 41827365", [licence, DYLAN]) == ["Leo_Licence.pdf"]


def test_cite_matches_a_numeric_date_written_either_way_round() -> None:
    """The record is month-first (04/22/2019); the answer repeats 05/10/2023 as printed."""
    record = {
        "content": "Name  Ava Rivera\nDate of birth  04/22/2019\nMMR  2  05/10/2023\n",
        "source_path": "/x/Ava_Vaccination_Record.txt",
    }
    assert cite("MMR 2 was given on 05/10/2023.", [record]) == ["Ava_Vaccination_Record.txt"]


def test_cite_finds_a_date_restated_in_prose() -> None:
    card = {
        "content": "HARBOR AUTO INSURANCE\nExpiration date  01/15/2027\nAustin, TX 78704",
        "source_path": "/x/Car_Insurance.pdf",
    }
    assert cite("It expires on 15 January 2027.", [DYLAN, card]) == ["Car_Insurance.pdf"]


def test_listing_expiries_is_answered_from_the_alert_dates(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [])
    documents = {
        "/x/Maya_Passport.pdf": "PASSPORT DETAILS\nDate of expiry: 2027-03-14",
        "/x/Sam_Passport.pdf": "PASSPORT DETAILS\nDate of expiry: 2030-05-17",
    }
    monkeypatch.setattr(agent.semantic, "document_texts", lambda: documents)
    monkeypatch.setattr(agent.semantic, "chunks_for", lambda _paths, limit=12: [])

    def boom(*_a, **_k):
        raise AssertionError("the model should not be asked")

    monkeypatch.setattr(agent.inference, "generate", boom)
    result = agent.ask("Which of our documents expire in the next 12 months?")
    assert "Maya Passport" in result["answer"]
    assert "Sam Passport" not in result["answer"]
    assert result["citations"] == ["Maya_Passport.pdf"]


def test_a_relations_number_is_not_the_persons_own_saved_number() -> None:
    from cogdex.agent import _memory_fact_answer

    facts = [{"subject": "Dylan Walter Hayes", "predicate": "passport number", "object": "P2468135"}]
    assert _memory_fact_answer("What is Dylan's passport number?", facts)
    assert _memory_fact_answer("What is Dylan's wife's passport number?", facts) is None


def test_a_dental_ppo_card_is_dental() -> None:
    from cogdex.insurance import classify

    assert classify("SMILE DENTAL PPO\nSubscriber: Sam\nMember ID: X1\nPayer 2") == "dental"
    assert classify("ACME HEALTH PPO\nSubscriber: Sam\nMember ID: X1\nDental: none") == "health"


def test_an_invented_length_of_time_is_rejected() -> None:
    from cogdex.agent import _unsupported_length

    chunk = {"content": "Valid from 10/01/2025 to 09/30/2028", "source_path": "/x/a.txt"}
    assert _unsupported_length("Valid for 3 years and 10 months.", [chunk])
    assert not _unsupported_length("Valid for 2 years and 11 months.", [chunk])


def test_cite_picks_the_petition_over_the_w2() -> None:
    w2 = {"content": "Form W-2\nEmployer  Acme Grid LLC\n", "source_path": "/x/Sam_W2.txt"}
    visa = {"content": "Petition\nPetitioner  Acme Grid LLC\n", "source_path": "/x/I797.txt"}
    assert cite("Acme Grid LLC", [w2, visa], "Which company petitioned for Sam?") == ["I797.txt"]
    plate = {"content": "Plate  482 NRK\n", "source_path": "/x/Title.txt"}
    assert cite("The plate is 482 NRK.", [w2, plate]) == ["Title.txt"]


def test_a_relations_number_is_not_the_persons_own_saved_number() -> None:
    from cogdex.agent import _memory_fact_answer

    facts = [{"subject": "Dylan Walter Hayes", "predicate": "passport number", "object": "P2468135"}]
    assert _memory_fact_answer("What is Dylan's passport number?", facts)
    assert _memory_fact_answer("What is Dylan's wife's passport number?", facts) is None


def test_a_dental_ppo_card_is_dental() -> None:
    from cogdex.insurance import classify

    assert classify("SMILE DENTAL PPO\nSubscriber: Sam\nMember ID: X1\nPayer 2") == "dental"
    assert classify("ACME HEALTH PPO\nSubscriber: Sam\nMember ID: X1\nDental: none") == "health"


def test_an_invented_length_of_time_is_rejected() -> None:
    from cogdex.agent import _unsupported_length

    chunk = {"content": "Valid from 10/01/2025 to 09/30/2028", "source_path": "/x/a.txt"}
    assert _unsupported_length("Valid for 3 years and 10 months.", [chunk])
    assert not _unsupported_length("Valid for 2 years and 11 months.", [chunk])


def test_cite_picks_the_petition_over_the_w2() -> None:
    w2 = {"content": "Form W-2\nEmployer  Acme Grid LLC\n", "source_path": "/x/Sam_W2.txt"}
    visa = {"content": "Petition\nPetitioner  Acme Grid LLC\n", "source_path": "/x/I797.txt"}
    assert cite("Acme Grid LLC", [w2, visa], "Which company petitioned for Sam?") == ["I797.txt"]
    plate = {"content": "Plate  482 NRK\n", "source_path": "/x/Title.txt"}
    assert cite("The plate is 482 NRK.", [w2, plate]) == ["Title.txt"]


def test_a_company_in_the_answer_cites_the_document_the_question_describes() -> None:
    from cogdex.agent import cite

    chunks = [
        {"source_path": "/d/Dev_Passport.txt", "content": "PASSPORT\nDev Prakash Menon\nIndia"},
        {"source_path": "/d/Dev_W2.txt", "content": "Employer CASCADE GRID SYSTEMS LLC wages"},
        {"source_path": "/d/Dev_I797.txt", "content": "PETITION Petitioner CASCADE GRID SYSTEMS LLC"},
    ]
    answer = "CASCADE GRID SYSTEMS LLC petitioned for Dev Prakash Menon's H1B."
    assert cite(answer, chunks, "Which company petitioned for Dev's H1B?") == ["Dev_I797.txt"]


def test_the_models_working_is_not_shown() -> None:
    from cogdex.agent import _without_working

    shown = (
        'From the context, specifically the `<document source="Card.txt">` block:\n'
        '- The "Card Expires" field is 04/11/2033.\n\n**Answer:**\nIt is valid until **April 11, 2033**.'
    )
    assert _without_working(shown) == "It is valid until **April 11, 2033**."
    draft = "Hi Sam,\n\nAnswer: yes, Friday works.\n\nThanks"
    assert _without_working(draft) == draft


def test_a_word_from_the_question_is_not_a_saved_memory() -> None:
    from cogdex.agent import from_memory

    facts = [{"subject": "Marcus", "predicate": "favorite color", "object": "green"}]
    chunks = [{"content": "PERMANENT RESIDENT CARD Card Expires 04/11/2033"}]
    answer = "Ingrid's green card is valid until 11 April 2033."
    assert not from_memory(answer, facts, chunks, "How long is Ingrid's green card valid?")
    assert from_memory("It is green.", facts, chunks, "What is Marcus's favorite color?")
    named = [{"subject": "Leo Rivera", "predicate": "full name", "object": "Leo Sam Rivera"}]
    assert not from_memory("Leo Sam Rivera's refund is $1,250.", named, chunks, "What is Leo's refund?")
    assert from_memory("It is Leo Sam Rivera.", named, chunks, "What is Leo's full name?")


def test_the_users_becomes_the_person_asked_about() -> None:
    from cogdex.agent import _name_the_owner

    answer = "The user's card expires on 11 April 2033."
    assert _name_the_owner(answer, "How long is Ingrid's card valid?").startswith("Ingrid's card")
    assert _name_the_owner(answer, "When does my card expire?").startswith("Your card")
    assert _name_the_owner(answer, "When does the card expire?") == answer


def test_an_answer_does_not_open_by_talking_about_documents() -> None:
    from cogdex.agent import _without_opener

    assert _without_opener("Based on the provided documents, your refund was $5.") == (
        "Your refund was $5."
    )
    assert _without_opener("Your refund was $5.") == "Your refund was $5."


def _fact(subject: str, predicate: str, value: str) -> dict:
    return {"subject": subject, "predicate": predicate, "object": value}


def test_an_old_saved_detail_still_reaches_the_model() -> None:
    from cogdex.agent import MAX_PROMPT_FACTS, facts_for

    newer = [_fact(f"Person {n}", "library card", f"77{n}") for n in range(60)]
    facts = [*newer, _fact("Leo", "allergy", "peanuts"), _fact("Home", "wifi password", "maple")]
    assert facts_for("What is Leo allergic to?", facts)[0]["object"] == "peanuts"
    assert facts_for("What's our wifi password?", facts)[0]["object"] == "maple"
    assert len(facts_for("Hello?", facts)) == MAX_PROMPT_FACTS
    assert facts_for("Hello?", facts)[0] == newer[0], "newest first when nothing matches"


@pytest.mark.parametrize(
    ("question", "answer", "wrong"),
    [
        ("What is Leo's shoe size?", "Leo's shoe size is 10.5.", True),
        ("What is Leo's shoe size?", "Sam's shoe size is 10.5.", True),
        ("What is Sam's shoe size?", "Sam's shoe size is 10.5.", False),
        ("What is my shoe size?", "Your shoe size is 10.5.", False),
        ("What is our car insurance policy number?", "It is HA-5521.", False),
        ("What is Maya's home policy number?", "It is LM-778.", False),
        ("What is Leo's policy number?", "It is LM-778.", True),
        ("What is Sam's wife's blood type?", "It is A+.", False),
    ],
)
def test_one_persons_detail_is_not_given_as_anothers(
    question: str, answer: str, wrong: bool
) -> None:
    from cogdex.agent import someone_elses_fact

    facts = [
        _fact("Leo", "allergy", "peanuts"),
        _fact("Sam Rivera", "shoe size", "10.5"),
        _fact("Sam Rivera", "car insurance policy number", "HA-5521"),
        _fact("Car", "tire size", "225/45R17"),
        _fact("Sam Rivera and Maya Rivera", "home insurance policy number", "LM-778"),
        _fact("Maya Rivera", "blood type", "A+"),
    ]
    assert someone_elses_fact(question, answer, facts, []) is wrong
    # A document that holds the value is judged by the document checks instead.
    assert not someone_elses_fact(question, answer, facts, [{"content": answer}])


def test_an_invented_visa_type_is_never_shown(tmp_path, monkeypatch) -> None:
    notice = {
        "content": "NOTICE OF ACTION I-797A\nBeneficiary MENON, DEV\nClass: H1B\n"
        "Valid from 10/01/2025 to 09/30/2028\n",
        "source_path": "/x/Dev_I797.pdf",
    }
    visitor = {
        "content": "B1/B2 VISA\nFull name: Priya Nair\nExpires: 2027-09-11\n",
        "source_path": "/x/Tourist_Visa_Priya.txt",
    }
    agent = _agent(tmp_path, [notice, visitor])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        d["source_path"]: d["content"] for d in (notice, visitor)
    }
    monkeypatch.setattr(
        agent.inference,
        "generate",
        lambda *_a, **_k: "Dev is a visitor with a B1/B2 visa, valid until 30 September 2028.",
    )
    result = agent.ask("Tell me about Dev's notice")
    assert "B1" not in result["answer"]
    assert result["citations"] == []


def test_a_letter_may_say_things_no_document_prints(tmp_path, monkeypatch) -> None:
    lease = {"content": "RESIDENTIAL LEASE\nLandlord Elena Vasquez\n", "source_path": "/x/Lease.txt"}
    agent = _agent(tmp_path, [lease])
    letter = "Dear Elena,\n\nPlease could Marcus visit on 14 March 2031?"
    monkeypatch.setattr(agent.inference, "generate", lambda *_a, **_k: letter)
    assert "Marcus" in agent.ask("Draft an email to my landlord")["answer"]


def test_the_cabins_wifi_is_not_given_for_another_house(tmp_path, monkeypatch) -> None:
    note = {
        "content": "wifi at the cabin: PineLodge5G\npassword maple-otter-88\nCall Greg about the boiler",
        "source_path": "/x/Note.png",
    }
    agent = _agent(tmp_path, [note])
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        note["source_path"]: note["content"]
    }
    monkeypatch.setattr(
        agent.inference, "generate", lambda *_a, **_k: "The wifi password is maple-otter-88."
    )
    for place in ("at Greg's house", "at home"):
        assert "maple" not in agent.ask(f"What is the wifi password {place}?")["answer"]
    assert "maple" in agent.ask("What is the wifi password at the cabin?")["answer"]


def test_what_dl_means_is_not_about_anyones_licence() -> None:
    assert meaning_reply("do you know what is dl ?") == "DL is short for driver's license."
    assert meaning_reply("what does EIN mean?").startswith("EIN is short for employer")
    assert meaning_reply("what's Leo's DL?") is None
    assert meaning_reply("what is the VIN?") is None


def test_a_follow_up_stays_with_the_same_person() -> None:
    known = {"leo", "maya"}
    chat = [
        {"role": "user", "content": "When does Leo's passport expire?"},
        {"role": "assistant", "content": "Leo's passport expires on 28 May 2027."},
        {"role": "user", "content": "do you know what is dl ?"},
    ]
    assert about_the_same_person("whats the driver's licence number ?", chat, known) == (
        "whats Leo's driver's licence number ?"
    )
    for own in ("What's my passport number?", "Maya's passport number?", "list all passports", "How much is the rent?"):
        assert about_the_same_person(own, chat, known) == own


def test_restating_the_question_is_not_the_answer() -> None:
    assert _without_opener("The user is asking for Leo's licence. It is 41827365.") == "It is 41827365."


def test_a_licence_number_is_read_without_the_model(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [LEO_LICENCE])
    monkeypatch.setattr(agent.semantic, "document_texts", lambda: {LEO_LICENCE["source_path"]: LEO_LICENCE["content"]})
    monkeypatch.setattr(agent.semantic, "chunks_for", lambda *a, **k: [LEO_LICENCE])
    monkeypatch.setattr(agent.inference, "generate", lambda *a, **k: pytest.fail("the model was asked"))
    for asked in ("whats Leo\u2019s dl ?", "What is Leo's driver's license number?"):
        result = agent.ask(asked)
        assert "41827365" in result["answer"]
        assert result["citations"] == ["LeoJames_Rivera_DriversLicence.pdf"]


def test_whose_is_asked_when_several_people_have_one(tmp_path, monkeypatch) -> None:
    pages = {
        LEO_LICENCE["source_path"]: LEO_LICENCE["content"],
        "/x/Maya_Drivers_Licence.txt": "DRIVER LICENSE\nFull name: Maya Rivera\nDL number: 55291803",
        "/x/Lab_Results.txt": "Riverside Lab\nGlucose 92 mg/dL",
    }
    agent = _agent(tmp_path, [LEO_LICENCE])
    monkeypatch.setattr(agent.semantic, "document_texts", lambda: pages)
    monkeypatch.setattr(agent.semantic, "chunks_for", lambda *a, **k: [LEO_LICENCE])
    monkeypatch.setattr(agent.inference, "generate", lambda *a, **k: pytest.fail("the model was asked"))
    asked = agent.ask("whats the dl number ?")["answer"]
    assert asked == "Whose driver's licence \u2014 Leo or Maya?"
    chat = [{"role": "user", "content": "whats the dl number ?"}, {"role": "assistant", "content": asked}]
    assert "41827365" in agent.ask("Leo", history=chat)["answer"]
    earlier = [{"role": "user", "content": "whats Leo's address?"}, {"role": "assistant", "content": "..."}]
    assert "41827365" in agent.ask("whats the dl number ?", history=earlier)["answer"]


def test_a_visa_number_does_not_answer_for_its_control_number() -> None:
    facts = [{"subject": "Leo James Rivera", "predicate": "visa number", "object": "K4410982"}]
    assert _memory_fact_answer("What is Leo's visa number?", facts)
    assert _memory_fact_answer("What is Leo's visa control number?", facts) is None


HEALTH_CARD = {
    "content": "AETNA\nHealth insurance member card\nID W1234 56789\nGRP: 868111-010-00002\n01 LEO RIVERA",
    "source_path": "/x/Aetna_Insurance.pdf",
}


@pytest.mark.parametrize("saved", ["W1234 56789", "W123456789"])
def test_a_saved_detail_links_to_the_document_that_prints_it(tmp_path, monkeypatch, saved) -> None:
    agent = _agent(tmp_path, [HEALTH_CARD])
    path = HEALTH_CARD["source_path"]
    monkeypatch.setattr(agent.semantic, "document_texts", lambda: {path: HEALTH_CARD["content"]})
    monkeypatch.setattr(agent.semantic, "documents_matching", lambda _match: {path: HEALTH_CARD["content"]})
    monkeypatch.setattr(agent.semantic, "chunks_for", lambda *a, **k: [HEALTH_CARD])
    monkeypatch.setattr(agent.inference, "generate", lambda *a, **k: f"The member ID is {saved}.")
    agent.episodic.remember(Fact("Leo Rivera", "health insurance member id", saved, source_msg_id=f"doc:{path}"))
    result = agent.ask("whats Leo's Health insurance member ID ?")
    assert saved in result["answer"]
    assert result["citations"] == ["Aetna_Insurance.pdf"]
    # A page that says something else is not offered as the source.
    assert agent._where_saved("Leo's member id", f"It is {saved}.", {path: "ID W9999 00000"}) == (["Saved memory"], [])


def test_a_typed_in_detail_is_still_from_saved_details(tmp_path, monkeypatch) -> None:
    agent = _agent(tmp_path, [HEALTH_CARD])
    monkeypatch.setattr(agent.semantic, "document_texts", lambda: {HEALTH_CARD["source_path"]: HEALTH_CARD["content"]})
    agent.episodic.remember(Fact("Leo Rivera", "locker number", "4471"))
    result = agent.ask("whats Leo's locker number?")
    assert "4471" in result["answer"] and result["citations"] == ["Saved memory"]


SHARED_CARD = """Texas Liability Insurance Card
Lone Prairie Mutual Automobile Insurance Company
1234567-LPM-01
Policy Number
Insured: MAYA E RIVERA, SAM RIVERA
Address: 12 EXAMPLE LN
After an accident, write down the other driver's license and plate numbers."""


def _shared_card(tmp_path):
    agent = _agent(tmp_path, [])
    pages = {"Lone Prairie.pdf": SHARED_CARD, **{f"{n}_Notes.txt": f"Name: {n} Rivera" for n in ("Maya", "Sam", "Leo")}}
    for name, text in pages.items():
        row = agent.semantic.conn.execute(
            "INSERT INTO chunks (embedding, content, source_path, chunk_index, content_hash) VALUES (?, ?, ?, 0, ?)",
            (bytes(4 * Settings().embedding_dim), text, f"/docs/{name}", name),
        ).lastrowid
        agent.semantic.conn.execute("INSERT INTO chunks_fts (rowid, content) VALUES (?, ?)", (row, text))
    return agent


@pytest.mark.parametrize(("person", "theirs"), [("Maya", True), ("Sam", True), ("Leo", False)])
def test_a_car_card_that_mentions_a_drivers_license_is_still_theirs(tmp_path, monkeypatch, person, theirs):
    """The small print made the card an ID document, and "Insured:" was not read as a name."""
    agent = _shared_card(tmp_path)
    monkeypatch.setattr(
        agent.inference, "generate", lambda *_a, **_k: f"{person}'s car insurance policy number is 1234567-LPM-01."
    )
    result = agent.ask(f"What's {person}'s car insurance policy number?")
    assert ("1234567-LPM-01" in result["answer"]) is theirs
    assert result["citations"] == (["Lone Prairie.pdf"] if theirs else [])


def test_the_card_is_not_given_to_someone_it_does_not_insure():
    from cogdex.memory.semantic import _is_policy_holder

    assert _is_policy_holder(SHARED_CARD, ["Sam"])
    assert _is_policy_holder("Named Insured\nLEO RIVERA and ANA RIVERA\n", ["Ana"])
    assert not _is_policy_holder(SHARED_CARD, ["Leo"])
    # A surname, or a name elsewhere on the page, is not who it insures.
    assert not _is_policy_holder(SHARED_CARD, ["Rivera"])
    assert not _is_policy_holder(f"{SHARED_CARD}\nAgent: Leo Hart", ["Leo"])


def test_a_policy_number_is_not_given_as_a_drivers_license_number(tmp_path):
    agent = _shared_card(tmp_path)
    chunks = [{"source_path": "/docs/Lone Prairie.pdf", "content": SHARED_CARD}]
    assert agent.semantic.someone_elses_id("What is Maya's driver's license number?", ["Lone Prairie.pdf"], chunks)
    assert not agent.semantic.someone_elses_id("What is Maya's car policy number?", ["Lone Prairie.pdf"], chunks)
