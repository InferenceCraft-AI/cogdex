"""Deleting for good: out of the files on disk, and not read back in later."""

from __future__ import annotations

import sqlite3

from cogdex.config import Settings
from cogdex.db.connection import SCRUB_PENDING_KEY, drop_index_tables
from cogdex.sync.worker import SYNC_DIR_MISSING_KEY, pause_sync

# Everything known about documents, apart from the search tables.
_DOCUMENT_TABLES = (
    "documents",
    "reviews",
    "expiry_notices",
    "sync_events",
    "skipped_files",
    "sync_jobs",
)
_PERSONAL_TABLES = ("facts", "chat_messages", "chats", "reminders")
_PERSONAL_SETTINGS = ("profile_photo", "active_chat_id")


def _empty(conn: sqlite3.Connection, tables: tuple[str, ...]) -> int:
    # Names come from the constants above, never from input.
    return sum(conn.execute(f"DELETE FROM {name}").rowcount for name in tables)


def forget_documents(conn: sqlite3.Connection, settings: Settings) -> int:
    """Forget every document, and stop reading the folder until asked to again.

    Its files are still there, so without the pause they would all be back after
    the next launch. Commit, then call ``scrub``. Returns documents removed.
    """
    # The first write takes the lock, so a file being read right now either is
    # already saved and goes with the rest, or finds the pause and is dropped.
    pause_sync(conn)
    removed = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    _empty(conn, _DOCUMENT_TABLES)
    drop_index_tables(conn, settings.embedding_dim)
    conn.execute("DELETE FROM settings WHERE key = ?", (SYNC_DIR_MISSING_KEY,))
    conn.execute(
        "INSERT OR REPLACE INTO settings(key, value) VALUES(?, '1')", (SCRUB_PENDING_KEY,)
    )
    return removed


def forget_everything(conn: sqlite3.Connection, settings: Settings) -> int:
    """Forget documents, saved details, chats and the photo. Then call ``scrub``."""
    removed = forget_documents(conn, settings) + _empty(conn, _PERSONAL_TABLES)
    conn.executemany("DELETE FROM settings WHERE key = ?", [(k,) for k in _PERSONAL_SETTINGS])
    return removed


def clear_logs(settings: Settings) -> None:
    """Empty the logs, which can name files. The running app keeps them open."""
    for path in settings.log_dir.glob("*.log"):
        try:
            if path.name.endswith(".1.log"):
                path.unlink()
            else:
                path.write_bytes(b"")
        except OSError:
            continue
