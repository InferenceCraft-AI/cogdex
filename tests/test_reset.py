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


SECRETS = ("quillfeather", "zx9988776", "factvalue77", "chatsecret")


def _files_naming_secrets(settings: Settings) -> set[str]:
    return {
        path.name
        for root in (settings.data_dir, settings.log_dir)
        for path in root.rglob("*")
        if path.is_file() and any(word.encode() in path.read_bytes().lower() for word in SECRETS)
    }


@pytest.fixture
def private(seeded: Settings, tmp_path: Path) -> Settings:
    """Enough personal text to spread over many pages, plus a log naming a file."""
    seeded.log_dir = tmp_path / "logs"
    seeded.log_dir.mkdir()
    for name in ("backend.log", "backend.1.log"):
        (seeded.log_dir / name).write_text("Skipped Quillfeather.pdf")
    note = seeded.sync_dir / "Quillfeather.txt"
    note.write_text("Passport Quillfeather ZX9988776 " * 200)
    with Database(seeded.resolved_db_path, embedding_dim=DIM) as conn:
        SemanticMemory(conn, seeded).ingest_file(note)
        EpisodicMemory(conn).remember(Fact("Quillfeather", "blood type", "FACTVALUE77"))
        chat = conn.execute("INSERT INTO chats (title) VALUES ('CHATSECRET')").lastrowid
        conn.execute(
            "INSERT INTO chat_messages (chat_id, role, content) VALUES (?, 'user', 'CHATSECRET')",
            (chat,),
        )
    assert "cogdex.db" in _files_naming_secrets(seeded)
    return seeded


def test_nothing_deleted_can_be_found_on_disk(private: Settings) -> None:
    # Another connection open meanwhile, as the folder watcher has in the app.
    from cogdex.db.connection import connect

    other = connect(private.resolved_db_path)
    try:
        cli.cmd_reset(argparse.Namespace(index=False, yes=True))
        assert _files_naming_secrets(private) == set()
    finally:
        other.close()


def test_a_blocked_scrub_is_finished_at_the_next_launch(private: Settings) -> None:
    import sqlite3

    from cogdex.db.connection import connect, scrub, scrub_if_pending
    from cogdex.erase import clear_logs, forget_everything

    with Database(private.resolved_db_path, embedding_dim=DIM) as conn:
        forget_everything(conn, private)
    clear_logs(private)
    busy = connect(private.resolved_db_path)
    busy.execute("BEGIN IMMEDIATE")
    with pytest.raises(sqlite3.OperationalError):
        scrub(private.resolved_db_path, timeout=0.1)
    busy.close()

    scrub_if_pending(private.resolved_db_path)
    assert _files_naming_secrets(private) == set()


def test_deleted_documents_do_not_come_back_from_the_folder(private: Settings) -> None:
    from cogdex.sync.worker import FolderWatcher, SyncHandler, process_pending_jobs, resume_sync

    cli.cmd_reset(argparse.Namespace(index=False, yes=True))
    watcher = FolderWatcher(private)
    watcher.watch(private.sync_dir)  # what the next launch does
    try:
        SyncHandler(private)._enqueue(private.sync_dir / "one.txt", is_directory=False)
        with Database(private.resolved_db_path, embedding_dim=DIM) as conn:
            assert process_pending_jobs(conn, private) == 0
            assert conn.execute("SELECT COUNT(*) FROM sync_jobs").fetchone()[0] == 0
            resume_sync(conn)
        assert _counts(private)["documents"] == 0

        watcher.watch(private.sync_dir)
        with Database(private.resolved_db_path, embedding_dim=DIM) as conn:
            process_pending_jobs(conn, private)
        assert _counts(private)["documents"] == 3
    finally:
        watcher.stop()


@pytest.mark.parametrize("whole_folder", [True, False])
def test_a_file_being_read_during_deletion_is_not_saved(
    private: Settings, monkeypatch, whole_folder: bool
) -> None:
    from cogdex.sync.worker import enqueue, process_pending_jobs

    late = private.sync_dir / "Late.txt"
    late.write_text("another quillfeather document")

    def embed(_self, texts):
        cli.cmd_reset(argparse.Namespace(index=False, yes=True))
        return [[0.1] * DIM for _ in texts]

    monkeypatch.setattr(SemanticMemory, "embed", embed)
    with Database(private.resolved_db_path, embedding_dim=DIM) as conn:
        enqueue(conn, private.sync_dir if whole_folder else late)
        process_pending_jobs(conn, private)
    assert _counts(private) == {"documents": 0, "chunks": 0, "facts": 0, "reminders": 0}
    assert _files_naming_secrets(private) == set()
