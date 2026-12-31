from cogdex import insurance
from cogdex.agent import NOT_FOUND_REPLY, Agent
from cogdex.config import Settings
from cogdex.db.connection import Database

HEALTH_CARD = (
    "Aetna\nChoice POS II\nID W4815 16234\n01 DYLAN WALTER HAYES\n"
    "PAYER NUMBER 60054 0706\nGRP: 123456-012-00001\nAetna Life Insurance Company"
)
CAR_POLICY = (
    "GEICO Auto Insurance Identification Card\nPolicy Number 6123-45-67-89\n"
    "Vehicle 2021 Toyota RAV4  VIN 2T3P1RFV5MC123456\nMedical payments coverage"
)
PASSPORT = "PASSPORT DETAILS\nFull name: DYLAN WALTER HAYES\nPassport number: P2468135"
IMMUNIZATIONS = "Immunization record\nMedical history reviewed\nFELIX DYLAN"


def test_classify_tells_health_cards_from_car_policies() -> None:
    assert insurance.classify(HEALTH_CARD) == "health"
    assert insurance.classify(CAR_POLICY) == "car"


def test_a_renters_policy_is_home_even_when_the_carrier_also_sells_car_insurance() -> None:
    """Progressive sells both. The page says homeowners and renters, so it is home."""
    text = (
        "Policy Number:\nNamed Insured:\nHomeowners Declaration Page\n"
        "Progressive Specialty Insurance Agency\nPlan Type: HO4\n"
        "Renters Protection Policy\nMedical Payments to Others\n"
    )
    assert insurance.classify(text) == "home"


def test_classify_ignores_documents_that_are_not_insurance() -> None:
    """ "Life" on an Aetna card and "Medical" on a record must not make them cards."""
    assert insurance.classify(PASSPORT) is None
    assert insurance.classify(IMMUNIZATIONS) is None


def test_classify_does_not_read_vin_inside_a_street_name() -> None:
    assert insurance.classify("Insurance mailing\n100 SAMPLE VINE ST") is None


def test_requested_kinds() -> None:
    assert insurance.requested_kinds("whats my insurance number") == set()
    assert insurance.requested_kinds("my health insurance id") == {"health"}
    assert insurance.requested_kinds("car insurance policy") == {"car"}
    assert insurance.requested_kinds("aetna insurance number") == {"health"}


def _agent(tmp_path, documents: dict[str, str]) -> tuple[Agent, list[str]]:
    conn = Database(tmp_path / "agent.db", embedding_dim=Settings().embedding_dim).__enter__()
    agent = Agent(conn, Settings())
    prompts: list[str] = []

    def generate(prompt, **_kwargs):
        prompts.append(prompt)
        return "W4815 16234" if "W4815" in prompt else "6123-45-67-89"

    def search(_query):
        raise AssertionError("an insurance question must answer from the chosen card only")

    agent.semantic.documents_matching = lambda _match: documents  # type: ignore[method-assign]
    agent.semantic.chunks_for = lambda sources: [  # type: ignore[method-assign]
        {"content": documents[s], "source_path": s, "chunk_index": 0} for s in sources
    ]
    agent.semantic.search = search  # type: ignore[method-assign]
    agent.inference.generate = generate  # type: ignore[method-assign]
    return agent, prompts


def test_ambiguous_question_asks_which_insurance(tmp_path) -> None:
    agent, prompts = _agent(
        tmp_path, {"/x/Aetna_Insurance.pdf": HEALTH_CARD, "/x/Geico.pdf": CAR_POLICY}
    )
    result = agent.ask("whats my insurance number")

    assert result["answer"] == (
        "Which insurance do you mean: health (Aetna Insurance) or car (Geico)?"
    )
    assert result["citations"] == []
    assert prompts == []


def test_reply_to_the_clarification_answers_the_original_question(tmp_path) -> None:
    agent, prompts = _agent(
        tmp_path, {"/x/Aetna_Insurance.pdf": HEALTH_CARD, "/x/Geico.pdf": CAR_POLICY}
    )
    history = [
        {"role": "user", "content": "whats my insurance number"},
        {"role": "assistant", "content": agent.ask("whats my insurance number")["answer"]},
    ]
    result = agent.ask("health", history=history)

    assert result["answer"] == "W4815 16234"
    assert result["citations"] == ["Aetna_Insurance.pdf"]
    assert "insurance member ID" in prompts[0]
    assert CAR_POLICY not in prompts[0]


def test_only_card_on_file_is_used_and_named(tmp_path) -> None:
    agent, prompts = _agent(
        tmp_path, {"/x/Aetna_Insurance.pdf": HEALTH_CARD, "/x/Dylan_Passport.pdf": PASSPORT}
    )
    result = agent.ask("whats my insurance number")

    assert result["answer"].startswith("W4815 16234\n\nThis is from your health insurance")
    assert result["citations"] == ["Aetna_Insurance.pdf"]
    assert "P2468135" not in prompts[0]


def test_named_kind_that_is_missing_says_so(tmp_path) -> None:
    agent, prompts = _agent(tmp_path, {"/x/Aetna_Insurance.pdf": HEALTH_CARD})
    result = agent.ask("what's my car insurance number")

    assert result["answer"] == (
        "I couldn't find car insurance in your files. "
        "The insurance I have is health (Aetna Insurance)."
    )
    assert prompts == []


def test_named_kind_with_no_insurance_on_file(tmp_path) -> None:
    agent, _ = _agent(tmp_path, {"/x/Dylan_Passport.pdf": PASSPORT})
    assert agent.ask("my car insurance number")["answer"] == (
        "I couldn't find car insurance in your files."
    )


def test_no_insurance_on_file_falls_back_to_normal_answering(tmp_path) -> None:
    agent, _ = _agent(tmp_path, {"/x/Dylan_Passport.pdf": PASSPORT})
    agent.semantic.search = lambda _query: []  # type: ignore[method-assign]
    agent.inference.generate = lambda *_a, **_k: "I do not know."  # type: ignore[method-assign]

    assert agent.ask("whats my insurance number")["answer"] == NOT_FOUND_REPLY


RENTERS_POLICY = (
    "Policy Number:\nNamed Insured:\nHomeowners Declaration Page\nHX445566\nSAM RIVERA\n"
    "03/20/2026\n03/20/2027\nPlan Type: HO4\nPolicy Inception:\nPolicy Expiration:\n"
    "Renters Protection Policy\n"
)


def test_the_model_is_told_when_a_policy_ends_if_the_page_does_not_say_plainly(tmp_path) -> None:
    documents = {"/x/Renters.pdf": RENTERS_POLICY}
    agent, prompts = _agent(tmp_path, documents)
    agent.semantic.document_texts = lambda: documents  # type: ignore[method-assign]
    agent.ask("When does my renters insurance expire?")
    assert "This policy ends on 20 March 2027." in prompts[-1]

    # The number is read off the page, without the model.
    assert "HX445566" in agent.ask("What is my renters insurance policy number?")["answer"]
    assert len(prompts) == 1


def test_an_insurance_number_is_asked_for_as_it_is_printed() -> None:
    for asked, printed in {
        "what is leo renter insurance number ?": "what is leo renter insurance policy number ?",
        "car insurance no.": "car insurance policy number",
        "Leo's health insurance number": "Leo's health insurance member ID",
        "my dental insurance card ID number?": "my dental insurance member ID?",
        "my insurance number": "my insurance number",
        "health insurance group number": "health insurance group number",
        "home insurance phone number": "home insurance phone number",
        "my car and health insurance number": "my car and health insurance number",
    }.items():
        assert insurance.name_the_number(asked) == printed


RENTERS = "Renters Insurance\nHO4\nNamed Insured: Leo Rivera\nPolicy Number: TXA445566\nPhone: 555-0100"


def test_a_renters_number_does_not_depend_on_the_question_before(tmp_path) -> None:
    agent, _ = _agent(tmp_path, {"/x/12 Renters Insurance.pdf": RENTERS})
    agent.semantic.document_texts = lambda: {"/x/12 Renters Insurance.pdf": RENTERS}  # type: ignore[method-assign]
    # The model had it right, and the check on its answer turned it down.
    agent.inference.generate = lambda *_a, **_k: "Leo's renters policy number is TXA445566."  # type: ignore[method-assign]
    before = [
        {"role": "user", "content": "What is my insurance policy number?"},
        {"role": "assistant", "content": "Which insurance do you mean: car or home?"},
    ]
    for history in ([], before):
        result = agent.ask("what is leo renter insurance number ?", history=history)
        assert "TXA445566" in result["answer"]
        assert result["citations"] == ["12 Renters Insurance.pdf"]


def test_a_tax_return_and_an_index_are_not_insurance() -> None:
    returned = "2025 FEDERAL TAX RETURN TOTALS (Form 1040):\nTotal tax: $1\nHealth insurance policy number"
    found = insurance.group_by_kind(
        {"/x/tax.pdf": returned, "/x/00_INDEX.txt": HEALTH_CARD, "/x/Aetna.pdf": HEALTH_CARD}
    )
    assert found == {"health": ["/x/Aetna.pdf"]}


def test_a_long_list_of_policies_is_asked_about_by_kind() -> None:
    found = {"health": ["/x/a.pdf", "/x/b.pdf", "/x/c.pdf"], "car": ["/x/d.pdf", "/x/e.pdf"], "home": ["/x/f.pdf"]}
    assert insurance.clarify(found) == "Which insurance do you mean: health, car, or home?"


def test_a_new_question_after_the_clarification_is_not_about_insurance(tmp_path) -> None:
    agent, _ = _agent(tmp_path, {"/x/Aetna_Insurance.pdf": HEALTH_CARD, "/x/Geico.pdf": CAR_POLICY})
    searched: list[str] = []
    agent.semantic.search = lambda query: searched.append(query) or []  # type: ignore[method-assign]
    agent.inference.generate = lambda *_a, **_k: "I do not know."  # type: ignore[method-assign]
    history = [
        {"role": "user", "content": "What is my insurance policy number?"},
        {"role": "assistant", "content": "Which insurance do you mean: health or car?"},
    ]
    assert agent.ask("Whats Leo\u2019s fav color ?", history=history)["answer"] == NOT_FOUND_REPLY
    assert searched and "insurance" not in searched[0]
    # A chat that was already stuck gets out as well.
    history += [{"role": "user", "content": "Whats Leo's fav color ?"}, history[1]]
    assert agent.ask("Whats Leo's fav color ?", history=history)["answer"] == NOT_FOUND_REPLY


def test_the_original_question_survives_being_asked_which_twice(tmp_path) -> None:
    agent, _ = _agent(tmp_path, {"/x/Aetna_Insurance.pdf": HEALTH_CARD, "/x/Geico.pdf": CAR_POLICY})
    which = {"role": "assistant", "content": "Which insurance do you mean: health or car?"}
    history = [{"role": "user", "content": "whats my insurance number"}, which]
    assert agent.ask("mine", history=history)["answer"].startswith(insurance.CLARIFY_PREFIX)
    history += [{"role": "user", "content": "mine"}, which]
    assert agent.ask("health", history=history)["answer"] == "W4815 16234"


def test_which_replies_pick_an_insurance() -> None:
    asked = "What is my insurance policy number?"
    for reply in (
        "health", "the car one", "Leo's dental card", "home insurance please", "I mean the health one",
        "car for Leo", "Aetna", "what about dental?", "renters", "mine", "all of them", "both", "pet",
        "health policy number", "I don't know", "Leo\u2019s", "car.",
    ):
        assert insurance.answers_clarify(reply, asked), reply
    for question in (
        "Whats Leo's fav color ?", "my home address", "What is my car payment?", "passport", "passport number",
        "When does my license expire?", "Who is Leo's doctor?", "How much rent do I pay?",
        "What is Leo's home address?", "when is my eye exam",
    ):
        assert not insurance.answers_clarify(question, asked), question


def test_a_health_card_without_a_policy_number_gives_its_member_id_and_says_so(tmp_path) -> None:
    agent, _ = _agent(tmp_path, {"/x/Aetna_Insurance.pdf": HEALTH_CARD, "/x/Geico.pdf": CAR_POLICY})
    asked = "What is my insurance policy number?"
    history = [{"role": "user", "content": asked}, {"role": "assistant", "content": agent.ask(asked)["answer"]}]
    result = agent.ask("health", history=history)
    assert result["answer"] == f"{insurance.MEMBER_ID_INSTEAD}\n\nW4815 16234"
    assert result["question"] == "health"
    assert result["citations"] == ["Aetna_Insurance.pdf"]

    agent.inference.generate = lambda *_a, **_k: "I do not know."  # type: ignore[method-assign]
    assert agent.ask("What is my health insurance policy number?")["answer"] == NOT_FOUND_REPLY


def test_a_printed_policy_number_is_never_swapped_for_a_member_id() -> None:
    asked = "my health insurance policy number"
    assert insurance.member_id_instead(asked, [HEALTH_CARD]) == "my health insurance member ID"
    assert insurance.member_id_instead(asked, [HEALTH_CARD + "\nPolicy No. 99812"]) is None
    assert insurance.member_id_instead("my insurance policy number", [HEALTH_CARD, CAR_POLICY]) is None
    assert insurance.member_id_instead("my health insurance group number", [HEALTH_CARD]) is None


LEO_CARD = "NORTHWIND HEALTH\nHealth insurance card\nMember: Leo Rivera\nMember ID: NWH551200\nGroup number: 4410"


def test_several_health_cards_are_listed_and_none_is_called_yours(tmp_path) -> None:
    documents = {"/x/Aetna_Insurance.pdf": HEALTH_CARD, "/x/Health_Card_Leo.txt": LEO_CARD, "/x/Geico.pdf": CAR_POLICY}
    agent, prompts = _agent(tmp_path, documents)
    for asked, lead in {
        "What is my insurance policy number?": "These cards show a member ID instead of a policy number:",
        "whats my insurance number": "More than one card shows a member ID:",
    }.items():
        which = {"role": "assistant", "content": agent.ask(asked)["answer"]}
        result = agent.ask("health", history=[{"role": "user", "content": asked}, which])
        assert result["answer"] == f"{lead}\n\n- Aetna Insurance: W4815 16234\n- Health Card Leo: NWH551200"
        assert result["citations"] == ["Aetna_Insurance.pdf", "Health_Card_Leo.txt"]
    assert prompts == []


def test_member_ids_are_listed_only_when_nothing_narrows_it_down() -> None:
    cards = {"/x/Aetna.pdf": HEALTH_CARD, "/x/Leo.txt": LEO_CARD}
    assert insurance.member_ids("What\u2019s my health insurance member ID?", cards)
    for asked in (
        "Leo's health insurance member ID", "health insurance member ID for Leo", "my Aetna insurance member ID",
        "my health insurance group number", "when does my health insurance member ID change?",
    ):
        assert insurance.member_ids(asked, cards) is None, asked
    assert insurance.member_ids("my health insurance member ID", {"/x/Leo.txt": LEO_CARD}) is None
    unread = {**cards, "/x/Scan.pdf": "Health insurance\nMember ID\nGroup number: 1"}
    assert insurance.member_ids("my health insurance member ID", unread) is None


def test_a_long_document_does_not_push_the_cards_out(tmp_path) -> None:
    """The pieces of a tax return that mention insurance never name the form."""
    returned = "2025 FEDERAL TAX RETURN TOTALS (Form 1040):\nTotal tax: $1"
    mentions = "Self-employed health insurance deduction"
    booklet = "Health insurance plan booklet\n" + "Covered services\n" * 200
    agent, _ = _agent(tmp_path, {"/x/tax.pdf": mentions, "/x/Booklet.pdf": booklet, "/x/Aetna.pdf": HEALTH_CARD})
    agent.semantic.document_texts = lambda: {  # type: ignore[method-assign]
        "/x/tax.pdf": f"{returned}\n{mentions}", "/x/Booklet.pdf": booklet, "/x/Aetna.pdf": HEALTH_CARD,
    }
    _, chunks, _ = agent._insurance_scope("my health insurance member ID")
    assert [c["source_path"] for c in chunks] == ["/x/Aetna.pdf", "/x/Booklet.pdf"]
