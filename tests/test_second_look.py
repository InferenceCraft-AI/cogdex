"""Reading one document on its own after the first attempt found nothing."""

from cogdex.agent import NOT_FOUND_REPLY, Agent, printed_in
from cogdex.config import Settings
from cogdex.db.connection import Database

RECEIPT = "Baked rice  55,000\nService  17,850\nTOTAL  281,435"
LEASE = "Rent is $1,850 a month."


def _agent(tmp_path, replies: list[str], documents: dict[str, str]) -> tuple[Agent, list[str]]:
    settings = Settings()
    conn = Database(tmp_path / "a.db", embedding_dim=settings.embedding_dim).__enter__()
    agent = Agent(conn, settings)
    agent.semantic.embed = lambda texts: [[0.1] * settings.embedding_dim for _ in texts]  # type: ignore[method-assign]
    for name, text in documents.items():
        (tmp_path / name).write_text(text)
        agent.semantic.ingest_file(tmp_path / name)
    prompts: list[str] = []

    def generate(prompt, **_kwargs):
        prompts.append(prompt)
        return replies[min(len(prompts), len(replies)) - 1]

    agent.inference.generate = generate  # type: ignore[method-assign]
    return agent, prompts


def test_a_file_named_like_the_question_is_read_alone(tmp_path) -> None:
    agent, prompts = _agent(
        tmp_path, ["I do not know.", "It cost 55,000."],
        {"Cafe_Lunch_Receipt.txt": RECEIPT, "Salado_Lease.txt": LEASE},
    )
    result = agent.ask("How much was the rice at the cafe lunch?")
    assert result["answer"] == "It cost 55,000."
    assert "17,850" in prompts[1] and "1,850 a month" not in prompts[1]


def test_a_value_the_document_does_not_print_is_not_believed(tmp_path) -> None:
    agent, _ = _agent(tmp_path, ["I do not know.", "The tip was 9,000."], {"Cafe_Lunch_Receipt.txt": RECEIPT})
    assert agent.ask("What was the tip at the cafe lunch?")["answer"] == NOT_FOUND_REPLY


def test_an_answer_found_the_first_time_is_not_asked_again(tmp_path) -> None:
    agent, prompts = _agent(tmp_path, ["The total was 281,435."], {"Cafe_Lunch_Receipt.txt": RECEIPT})
    agent.ask("What was the total at the cafe lunch?")
    assert len(prompts) == 1


def test_the_largest_row_of_a_long_list_is_not_guessed(tmp_path) -> None:
    rows = "Day,Bill\n" + "".join(f"Day {i},{i}.50\n" for i in range(900))
    agent, _ = _agent(tmp_path, ["The largest bill is 41.50."], {"Tips.csv": rows})
    assert "every row of Tips.csv" in agent.ask("What was the largest bill in the tips file?")["answer"]


def test_printed_in_reads_numbers_the_way_people_write_them() -> None:
    assert printed_in("The deposit is 2,670 Euro.", "Die Kaution beträgt 2.670 Euro.")
    assert printed_in("It is locked until April 16, 2013.", "until 4/16/2013")
    assert printed_in("It costs $15.00.", "15 dólares")
    assert not printed_in("The tip was 9,000.", "TOTAL 46,000")
    assert not printed_in("It was sent by Peter Hill.", "From: Rick Redfield")


def test_the_document_printing_the_rare_word_is_also_read(tmp_path) -> None:
    from cogdex.config import Settings
    from cogdex.db.connection import Database
    from cogdex.memory.semantic import SemanticMemory

    pages = {f"Paper_{n}.txt": f"Nia Cole\npage {n}" for n in range(5)}
    pages["till.txt"] = "PHARMACY\nPatient: Nia Cole\nLisinopril 10mg"
    with Database(tmp_path / "m.db", embedding_dim=8) as conn:
        memory = SemanticMemory(conn, Settings(embedding_dim=8))
        memory.embed = lambda texts: [[0.2] * 8 for _ in texts]
        for name, text in pages.items():
            (tmp_path / name).write_text(text)
            memory.ingest_file(tmp_path / name)
        hits = [{"source_path": str(tmp_path / f"Paper_{n}.txt")} for n in range(4)]
        found = memory.likeliest_documents("What dose of lisinopril does Nia take?", hits)
        assert found[-1].endswith("till.txt") and len(found) == 4
        # Every paper has her name, so her name alone picks none.
        assert len(memory.likeliest_documents("Where is Nia?", hits)) == 3


def test_every_document_an_answer_names_can_be_opened(tmp_path) -> None:
    from cogdex.agent import Agent
    from cogdex.config import Settings
    from cogdex.db.connection import Database

    settings = Settings(embedding_dim=8)
    with Database(tmp_path / "m.db", embedding_dim=8) as conn:
        agent = Agent(conn, settings)
        agent.semantic.embed = lambda texts: [[0.2] * 8 for _ in texts]
        for n in range(14):
            # The first is long enough to use up the limit alone.
            page = f"CARD {n}\nDate of expiry: 2027-03-{n + 10}\n" + ("Terms apply to this card.\n" * (900 if n == 0 else 1))
            (tmp_path / f"Card_{n}.txt").write_text(page)
            agent.semantic.ingest_file(tmp_path / f"Card_{n}.txt")
        result = agent.ask("Which documents expire in 2027?")
    sent = {chunk["source_path"].split("/")[-1] for chunk in result["sources"]}
    assert len(result["citations"]) == 14
    assert set(result["citations"]) == sent
