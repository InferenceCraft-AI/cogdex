from datetime import date

from cogdex import travel
from cogdex.agent import Agent
from cogdex.config import Settings
from cogdex.db.connection import Database

# As PDF extraction flattens the CBP table: one cell per line.
I94 = """View Travel History
Travel History Results
Document Number: P2468135
Document Country of Issuance: India
Row
DATE
TYPE
LOCATION
1
2024-04-17
Arrival
ATL
2
2024-04-12
Departure
HOU
3
2019-08-14
Arrival
WAS
4
2019-07-30
Departure
CHI
5
2019-03-21
Arrival
HOU
6
2019-03-11
Departure
Unavailable
https://i94.cbp.dhs.gov/search/history-search/results"""


def test_departure_is_paired_with_the_following_arrival() -> None:
    trips = travel.trips(travel.crossings(I94))
    latest = trips[0]
    assert latest.left and latest.left.when == date(2024, 4, 12) and latest.left.port == "HOU"
    assert latest.returned and latest.returned.when == date(2024, 4, 17)
    assert len(trips) == 3


def test_overlapping_chunks_do_not_duplicate_trips() -> None:
    assert len(travel.trips(travel.crossings(I94 + "\n" + I94))) == 3


def test_year_in_the_question_narrows_the_list() -> None:
    summary = travel.summarize(I94, "when did I visit india in 2024")
    assert "Trips outside the United States in 2024 (1 trip in total):" in summary
    assert "from 12 April 2024 to 17 April 2024 (5 days): left from HOU, returned through ATL" in summary
    assert "2019" not in summary.split("in total):")[1]


def test_year_with_no_trips_says_so() -> None:
    assert "No trips outside the United States are recorded in 2021." in travel.summarize(
        I94, "did I travel in 2021"
    )


def test_counts_trips_in_a_year() -> None:
    assert "(2 trips in total)" in travel.summarize(I94, "how many times did I travel in 2019")


def test_last_trip_gets_only_the_most_recent() -> None:
    summary = travel.summarize(I94, "when was my last trip")
    assert "Most recent trip" in summary
    assert "2019" not in summary


def test_unavailable_port_is_worded_plainly() -> None:
    assert "left from an unrecorded port" in travel.summarize(I94, "trips in 2019")


def test_names_destination() -> None:
    assert travel.names_destination("when did I visit india in 2024")
    assert travel.names_destination("when was my trip to Chennai")
    assert not travel.names_destination("when was my last trip")
    assert not travel.names_destination("did I travel in 2021")


def _agent(tmp_path, chunks, answer):
    conn = Database(tmp_path / "agent.db", embedding_dim=Settings().embedding_dim).__enter__()
    agent = Agent(conn, Settings())
    prompts: list[str] = []
    agent.semantic.search = lambda _q: chunks  # type: ignore[method-assign]

    def generate(prompt, **_kwargs):
        prompts.append(prompt)
        return answer

    agent.inference.generate = generate  # type: ignore[method-assign]
    return agent, prompts


RECORD = {"content": I94, "source_path": "/x/Dylan_Travel_History.pdf", "chunk_index": 0}


def test_travel_lookup_is_answered_as_a_table_without_the_model(tmp_path) -> None:
    agent, prompts = _agent(tmp_path, [RECORD], "the model must not be asked")
    result = agent.ask("when did I visit india in 2024")

    assert prompts == []
    assert result["citations"] == ["Dylan_Travel_History.pdf"]
    assert result["answer"] == (
        "You were outside the United States once in 2024:\n\n"
        "| Left the US | Departure port | Returned to the US | Port of entry | Days away |\n"
        "|---|---|---|---|---|\n"
        "| 12 Apr 2024 | HOU (Houston) | 17 Apr 2024 | ATL (Atlanta) | 5 |\n\n"
        + travel.DESTINATION_NOTE
    )


def test_ports_of_entry_follow_up_keeps_the_year_asked_before(tmp_path) -> None:
    agent, _ = _agent(tmp_path, [RECORD], "unused")
    answer = agent.ask(
        "what were the port of entries?",
        history=[
            {"role": "user", "content": "how many times did I travel in 2019"},
            {"role": "assistant", "content": "twice"},
        ],
    )["answer"]

    assert answer.startswith("You were outside the United States twice in 2019:")
    assert "| WAS (Washington) |" in answer
    assert "2024" not in answer


def test_ports_of_entry_on_their_own_list_every_trip(tmp_path) -> None:
    answer = _agent(tmp_path, [RECORD], "unused")[0].ask("what were the port of entries?")["answer"]
    assert answer.startswith("Your US travel record shows 3 trips")
    assert answer.count("\n| ") == 4  # header + 3 trips
    assert "| Not recorded |" in answer


def test_no_destination_note_without_a_destination(tmp_path) -> None:
    agent, _ = _agent(tmp_path, [RECORD], "unused")
    assert travel.DESTINATION_NOTE not in agent.ask("when was my last trip")["answer"]


def test_writing_request_goes_to_the_model_with_trips_not_the_raw_table(tmp_path) -> None:
    agent, prompts = _agent(tmp_path, [RECORD], "Dear HR, …")
    agent.ask("draft an email to HR listing my trips in 2024")

    assert "US TRAVEL HISTORY" in prompts[0]
    assert "Arrival\nATL" not in prompts[0]
    assert "a person born then" not in prompts[0]


def test_clock_question_is_not_folded_into_the_next_search(tmp_path) -> None:
    agent, _ = _agent(tmp_path, [RECORD], "ok")
    queries: list[str] = []
    agent.semantic.search = lambda q: queries.append(q) or [RECORD]  # type: ignore[method-assign]

    agent.ask(
        "when did I visit india in 2024",
        history=[
            {"role": "user", "content": "what time is it now ?"},
            {"role": "assistant", "content": "It's 4:05 PM CDT on Sunday, 27 September 2026."},
        ],
    )
    assert queries == ["when did I visit india in 2024"]
