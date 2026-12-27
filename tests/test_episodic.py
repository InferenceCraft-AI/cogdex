from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.memory.episodic import EpisodicMemory, Fact


def test_remember_and_recall(tmp_path) -> None:
    db_path = tmp_path / "facts.db"
    with Database(db_path, embedding_dim=Settings().embedding_dim) as conn:
        mem = EpisodicMemory(conn)
        fact_id = mem.remember(Fact("Dylan", "place_of_issue", "Houston"))
        assert fact_id > 0
        rows = mem.recall(subject="Dylan", predicate="place_of_issue")
        assert len(rows) == 1
        assert rows[0]["object"] == "Houston"
        assert "Houston" in mem.format_for_prompt(rows)


def test_forget_and_clear(tmp_path) -> None:
    db_path = tmp_path / "facts.db"
    with Database(db_path, embedding_dim=Settings().embedding_dim) as conn:
        mem = EpisodicMemory(conn)
        a = mem.remember(Fact("Dylan", "first_name", "Dylan Walter"))
        mem.remember(Fact("Dylan", "city", "Chennai"))
        assert mem.forget(a)
        assert len(mem.recall()) == 1
        assert mem.clear() == 1
        assert mem.recall() == []
