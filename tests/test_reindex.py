import argparse
from pathlib import Path

import pytest

from cogdex import cli
from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.inference.ollama import OllamaError
from cogdex.memory.episodic import EpisodicMemory, Fact
from cogdex.memory.semantic import SemanticMemory

DIM = 8


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "cogdex.db",
        sync_dir=tmp_path / "sync",
        embedding_dim=DIM,
    )


@pytest.fixture
def seeded(settings: Settings, monkeypatch) -> Settings:
    """A sync folder with two notes indexed, plus one stored fact."""
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(
        SemanticMemory, "embed", lambda _self, texts: [[0.1] * DIM for _ in texts]
    )
    settings.ensure_dirs()
    (settings.sync_dir / "one.txt").write_text("first note about passports")
    (settings.sync_dir / "two.txt").write_text("second note about insurance")

    with Database(settings.resolved_db_path, embedding_dim=DIM) as conn:
        SemanticMemory(conn, settings).ingest_path(settings.sync_dir)
        EpisodicMemory(conn).remember(Fact("Dylan", "city", "Chennai"))
    return settings


def _counts(settings: Settings) -> tuple[int, int, int]:
    with Database(settings.resolved_db_path, embedding_dim=DIM) as conn:
        return tuple(
            conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("documents", "chunks", "facts")
        )


def _args(**kwargs) -> argparse.Namespace:
    return argparse.Namespace(path=None, yes=True, **kwargs)


def test_reindex_rebuilds_the_index_and_keeps_facts(seeded: Settings) -> None:
    assert _counts(seeded) == (2, 2, 1)

    cli.cmd_reindex(_args())

    documents, chunks, facts = _counts(seeded)
    assert documents == 2
    assert chunks == 2
    assert facts == 1, "reindex must not touch episodic memory"


def test_reindex_picks_up_deleted_and_changed_files(seeded: Settings) -> None:
    (seeded.sync_dir / "one.txt").unlink()
    (seeded.sync_dir / "three.txt").write_text("third note about vaccination")

    cli.cmd_reindex(_args())

    with Database(seeded.resolved_db_path, embedding_dim=DIM) as conn:
        paths = {
            Path(row["path"]).name
            for row in conn.execute("SELECT path FROM documents").fetchall()
        }
    assert paths == {"two.txt", "three.txt"}


def test_declining_confirmation_changes_nothing(seeded: Settings, monkeypatch) -> None:
    monkeypatch.setattr(cli.Confirm, "ask", lambda *_a, **_k: False)

    cli.cmd_reindex(argparse.Namespace(path=None, yes=False))

    assert _counts(seeded) == (2, 2, 1)


def test_failed_reingest_rolls_back_to_the_old_index(seeded: Settings, monkeypatch) -> None:
    """A mid-run failure must not leave the user with an empty index."""

    def explode(_self, _texts):
        raise OllamaError("ollama is down")

    monkeypatch.setattr(SemanticMemory, "embed", explode)

    with pytest.raises(SystemExit):
        cli.cmd_reindex(_args())

    assert _counts(seeded) == (2, 2, 1)


def test_reindex_accepts_an_explicit_path(seeded: Settings, tmp_path: Path) -> None:
    elsewhere = tmp_path / "other"
    elsewhere.mkdir()
    (elsewhere / "solo.md").write_text("a note kept outside the sync folder")

    cli.cmd_reindex(argparse.Namespace(path=elsewhere, yes=True))

    with Database(seeded.resolved_db_path, embedding_dim=DIM) as conn:
        paths = [
            Path(row["path"]).name
            for row in conn.execute("SELECT path FROM documents").fetchall()
        ]
    assert paths == ["solo.md"]


def test_reindex_never_drops_what_it_cannot_read(seeded: Settings, tmp_path: Path) -> None:
    """Documents from elsewhere, now damaged, or in a missing folder all stay."""
    outside = tmp_path / "Lease.txt"
    unplugged = tmp_path / "Will.txt"
    for path in (outside, unplugged):
        path.write_text(f"text of {path.name}")
    with Database(seeded.resolved_db_path, embedding_dim=DIM) as conn:
        for path in (outside, unplugged):
            SemanticMemory(conn, seeded).ingest_file(path)
    unplugged.unlink()
    (seeded.sync_dir / "one.txt").write_text("")
    (seeded.sync_dir / "photo.jpg").write_bytes(b"not a photo")

    cli.cmd_reindex(_args())
    assert _counts(seeded) == (4, 4, 1)

    seeded.sync_dir.rename(tmp_path / "moved")
    with pytest.raises(SystemExit):
        cli.cmd_reindex(_args())
    assert _counts(seeded) == (4, 4, 1)
