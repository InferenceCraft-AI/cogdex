import argparse
from pathlib import Path

import pytest

from cogdex import cli
from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.memory.episodic import EpisodicMemory, Fact
from cogdex.memory.semantic import SemanticMemory

DIM = 8


@pytest.fixture
def seeded(tmp_path: Path, monkeypatch) -> Settings:
    """A database holding two indexed notes, one fact, and one reminder."""
    settings = Settings(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "cogdex.db",
        sync_dir=tmp_path / "sync",
        embedding_dim=DIM,
    )
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(
        SemanticMemory, "embed", lambda _self, texts: [[0.1] * DIM for _ in texts]
    )
    settings.ensure_dirs()
    (settings.sync_dir / "one.txt").write_text("first note")
    (settings.sync_dir / "two.txt").write_text("second note")

    with Database(settings.resolved_db_path, embedding_dim=DIM) as conn:
        SemanticMemory(conn, settings).ingest_path(settings.sync_dir)
        EpisodicMemory(conn).remember(Fact("Dylan", "city", "Chennai"))
        conn.execute(
            "INSERT INTO reminders(title, due_at) VALUES ('renew passport', '2027-05-19')"
        )
    return settings


def _counts(settings: Settings) -> dict[str, int]:
    with Database(settings.resolved_db_path, embedding_dim=DIM) as conn:
        return {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("documents", "chunks", "facts", "reminders")
        }


def test_reset_clears_everything(seeded: Settings) -> None:
    cli.cmd_reset(argparse.Namespace(index=False, yes=True))

    assert _counts(seeded) == {"documents": 0, "chunks": 0, "facts": 0, "reminders": 0}


def test_reset_index_keeps_facts_and_reminders(seeded: Settings) -> None:
    cli.cmd_reset(argparse.Namespace(index=True, yes=True))

    counts = _counts(seeded)
    assert counts["documents"] == 0
    assert counts["chunks"] == 0
    assert counts["facts"] == 1
    assert counts["reminders"] == 1


def test_reset_preserves_embedding_dimension(seeded: Settings) -> None:
    """Wiping settings would make the next open rebuild the vector table."""
    cli.cmd_reset(argparse.Namespace(index=False, yes=True))

    with Database(seeded.resolved_db_path, embedding_dim=DIM) as conn:
        recorded = conn.execute(
            "SELECT value FROM settings WHERE key = 'embedding_dim'"
        ).fetchone()
    assert recorded[0] == str(DIM)


def test_declining_confirmation_changes_nothing(seeded: Settings, monkeypatch) -> None:
    monkeypatch.setattr(cli.Confirm, "ask", lambda *_a, **_k: False)

    cli.cmd_reset(argparse.Namespace(index=False, yes=False))

    assert _counts(seeded) == {"documents": 2, "chunks": 2, "facts": 1, "reminders": 1}


def test_reset_on_empty_database_is_a_noop(seeded: Settings, monkeypatch) -> None:
    cli.cmd_reset(argparse.Namespace(index=False, yes=True))

    # A second pass must not prompt or fail on an already-empty database.
    def refuse(*_a, **_k):
        raise AssertionError("should not prompt when there is nothing to delete")

    monkeypatch.setattr(cli.Confirm, "ask", refuse)
    cli.cmd_reset(argparse.Namespace(index=False, yes=False))


def test_reindex_works_after_a_full_reset(seeded: Settings) -> None:
    """The vector table must survive a reset well enough to accept new rows."""
    cli.cmd_reset(argparse.Namespace(index=False, yes=True))
    cli.cmd_reindex(argparse.Namespace(path=None, yes=True))

    counts = _counts(seeded)
    assert counts["documents"] == 2
    assert counts["chunks"] == 2
