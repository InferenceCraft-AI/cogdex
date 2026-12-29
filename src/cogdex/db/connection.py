import sqlite3
import time
from pathlib import Path
from types import TracebackType

from cogdex.config import get_settings


def _import_sqlite3() -> sqlite3:
    try:
        import pysqlite3 as sqlite3  # type: ignore[no-redef]
    except ImportError:
        import sqlite3  # type: ignore[no-redef]

    return sqlite3


def connect(path: Path) -> sqlite3.Connection:
    """Open SQLite with sqlite-vec loaded."""
    sqlite3 = _import_sqlite3()
    path.parent.mkdir(parents=True, exist_ok=True)

    # check_same_thread=False: FastAPI may run a dependency's setup and its teardown
    # on different threadpool threads. Each connection is still owned by exactly one
    # caller at a time, so the guard is redundant here but would reject the teardown.
    db = sqlite3.connect(path, check_same_thread=False)
    db.row_factory = sqlite3.Row

    db.execute("PRAGMA busy_timeout=5000")
    # WAL lets the sync worker and API hold concurrent connections to one file.
    # On a new file, two connections switching at once fail fast with "locked"
    # (SQLite skips the busy wait to avoid a deadlock), so retry briefly. Each try
    # can also sit in busy_timeout when another app holds the file, hence a
    # deadline rather than a count.
    deadline = time.monotonic() + 8.0
    while True:
        try:
            db.execute("PRAGMA journal_mode=WAL")
            break
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or time.monotonic() > deadline:
                raise
            time.sleep(0.1)

    if not hasattr(db, "enable_load_extension"):
        raise RuntimeError(
            "This Python build cannot load SQLite extensions. "
            "Use `uv sync` so uv provides a compatible Python, or install pysqlite3-binary."
        )

    import sqlite_vec

    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    return db


class Database:
    """Context-managed SQLite connection with schema initialization."""

    def __init__(self, path: Path, embedding_dim: int | None = None) -> None:
        self.path = path
        self.embedding_dim = (
            embedding_dim if embedding_dim is not None else get_settings().embedding_dim
        )
        self.conn: sqlite3.Connection | None = None

    def __enter__(self) -> sqlite3.Connection:
        self.conn = connect(self.path)
        init_schema(self.conn, embedding_dim=self.embedding_dim)
        return self.conn

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self.conn is not None:
            if exc_type is None:
                self.conn.commit()
            self.conn.close()
            self.conn = None


def create_index_tables(conn: sqlite3.Connection, embedding_dim: int) -> None:
    """The two search tables, vector and keyword, if they do not exist."""
    # vec0 table is dimension-specific; create if missing.
    # Non-vector columns need a leading '+' (sqlite-vec auxiliary columns).
    conn.execute(
        f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING vec0(
            embedding float[{embedding_dim}],
            +content TEXT,
            +source_path TEXT,
            +chunk_index INTEGER,
            +content_hash TEXT
        )
        """
    )

    # Keyword half of hybrid retrieval. Nearest-neighbour search alone misses exact
    # tokens — a passport number or a date is a rare string, not a direction in
    # embedding space. Rows are keyed by chunks.rowid and kept in sync by
    # SemanticMemory, since SQLite cannot put triggers on a virtual table.
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            content,
            tokenize = 'unicode61 remove_diacritics 2'
        )
        """
    )


SCRUB_PENDING_KEY = "scrub_pending"


def drop_index_tables(conn: sqlite3.Connection, embedding_dim: int) -> None:
    """Empty the search tables by replacing them.

    DELETE is not enough: both keep deleted text and vectors in their own storage,
    where a copy of the file would still show a passport number.
    """
    conn.execute("DROP TABLE IF EXISTS chunks")
    conn.execute("DROP TABLE IF EXISTS chunks_fts")
    create_index_tables(conn, embedding_dim)


def scrub(path: Path, timeout: float = 10.0) -> None:
    """Rewrite the database file so deleted rows are gone from it, not just hidden.

    Raises sqlite3.OperationalError if another connection stays in the way.
    """
    conn = connect(path)
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                conn.execute("VACUUM")
                # The write-ahead log is a second file with the old pages in it.
                if not conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                    break
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc) or time.monotonic() > deadline:
                    raise
            if time.monotonic() > deadline:
                raise sqlite3.OperationalError("database is locked")
            time.sleep(0.1)
        conn.execute("DELETE FROM settings WHERE key = ?", (SCRUB_PENDING_KEY,))
        conn.commit()
    finally:
        conn.close()


def scrub_if_pending(path: Path) -> None:
    """Finish a scrub that an earlier run could not."""
    conn = connect(path)
    try:
        pending = conn.execute(
            "SELECT 1 FROM settings WHERE key = ?", (SCRUB_PENDING_KEY,)
        ).fetchone()
    finally:
        conn.close()
    if pending:
        scrub(path)


def init_schema(
    conn: sqlite3.Connection,
    embedding_dim: int = 768,
    embedding_model: str | None = None,
) -> None:
    schema_path = Path(__file__).parent / "schema.sql"
    conn.executescript(schema_path.read_text())

    settings = get_settings()
    if embedding_model is None:
        embedding_model = settings.embedding_model
    embedding_prompts = settings.embedding_prompts

    # Recreate vec0 table if auxiliary columns or embedding dim are wrong.
    existing = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'chunks'"
    ).fetchone()
    sql = existing[0] if existing else None
    needs_recreate = bool(
        sql
        and (
            "+content" not in sql
            or f"float[{embedding_dim}]" not in sql
        )
    )
    if needs_recreate:
        conn.execute("DROP TABLE chunks")
        conn.execute("DROP TABLE IF EXISTS chunks_fts")
        conn.execute("DELETE FROM documents")
        conn.commit()

    create_index_tables(conn, embedding_dim)

    # Backfill an index that was built before the keyword half existed, so hybrid
    # search works without asking for a reindex and its embedding calls.
    indexed = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    if indexed and not conn.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0]:
        conn.execute("INSERT INTO chunks_fts (rowid, content) SELECT rowid, content FROM chunks")
        conn.commit()

    # Only write when the value actually changes. Opening the database must not
    # start a write transaction: long-lived readers (the chat REPL) hold their
    # connection open for the whole session and would keep a write lock forever.
    recorded = conn.execute(
        "SELECT value FROM settings WHERE key = 'embedding_dim'"
    ).fetchone()
    if recorded is None or recorded[0] != str(embedding_dim):
        conn.execute(
            "INSERT INTO settings(key, value) VALUES('embedding_dim', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(embedding_dim),),
        )
        conn.commit()

    # Vectors from two embedding models (or two prompt schemes) cannot be mixed.
    # Drop the index so the sync worker rebuilds it; episodic memory stays.
    recorded_model = conn.execute(
        "SELECT value FROM settings WHERE key = 'embedding_model'"
    ).fetchone()
    recorded_prompts = conn.execute(
        "SELECT value FROM settings WHERE key = 'embedding_prompts'"
    ).fetchone()
    model_changed = recorded_model is not None and recorded_model[0] != embedding_model
    prompts_changed = (recorded_prompts[0] if recorded_prompts else None) != embedding_prompts
    indexed = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    if indexed and (model_changed or prompts_changed):
        conn.execute("DELETE FROM chunks")
        conn.execute("DELETE FROM chunks_fts")
        conn.execute("DELETE FROM documents")
        conn.execute("DELETE FROM reviews")
        conn.commit()
    for key, value in (
        ("embedding_model", embedding_model),
        ("embedding_prompts", embedding_prompts),
    ):
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None or row[0] != value:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            conn.commit()

    migrate_chat_threads(conn)
    migrate_fact_sources(conn)
    migrate_expiry_labels(conn)

    # sync_events shipped without this column for one dev build.
    if "facts_removed" not in {row[1] for row in conn.execute("PRAGMA table_info(sync_events)")}:
        conn.execute(
            "ALTER TABLE sync_events ADD COLUMN facts_removed INTEGER NOT NULL DEFAULT 0"
        )
        conn.commit()


def migrate_fact_sources(conn: sqlite3.Connection) -> None:
    """Point facts saved from a review at the document ("doc:<path>") instead.

    The review row is deleted on Rebuild and Clear index, which would strand the
    link that lets deleting a file forget what was saved from it.
    """
    linked = """
        FROM reviews r WHERE facts.source_msg_id = 'review:' || r.id
    """
    pending = conn.execute(
        f"SELECT COUNT(*) FROM facts WHERE source_msg_id LIKE 'review:%' AND EXISTS (SELECT 1 {linked})"
    ).fetchone()[0]
    if not pending:
        return
    conn.execute(
        f"""
        UPDATE facts SET source_msg_id = 'doc:' || (SELECT r.path {linked})
        WHERE source_msg_id LIKE 'review:%' AND EXISTS (SELECT 1 {linked})
        """
    )
    conn.commit()


def migrate_expiry_labels(conn: sqlite3.Connection) -> None:
    """Say which document a saved "date of expiry" is from.

    Older versions saved a visa's, a licence's and a passport's under that one label.
    """
    labels = {
        "passport": "passport",
        "visa": "visa",
        "licence": "driver's licence",
        "approval": "approval notice",
    }
    # Look before writing: even an update of nothing takes the write lock.
    unlabelled = conn.execute(
        """
        SELECT facts.id, r.kind FROM facts
        JOIN reviews r ON facts.source_msg_id = 'doc:' || r.path
        WHERE facts.predicate = 'date of expiry'
        """
    ).fetchall()
    renamed = [
        (f"{labels[kind]} date of expiry", fact) for fact, kind in unlabelled if kind in labels
    ]
    if renamed:
        conn.executemany("UPDATE facts SET predicate = ? WHERE id = ?", renamed)
        conn.commit()


def migrate_chat_threads(conn: sqlite3.Connection) -> None:
    """Attach older single-thread chat_messages rows to a chats record."""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(chat_messages)")}
    if "chat_id" not in cols:
        conn.execute("ALTER TABLE chat_messages ADD COLUMN chat_id INTEGER REFERENCES chats(id)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_chat_messages_chat ON chat_messages(chat_id, id)"
    )
    orphans = conn.execute(
        "SELECT COUNT(*) FROM chat_messages WHERE chat_id IS NULL"
    ).fetchone()[0]
    if not orphans:
        return
    first = conn.execute(
        "SELECT content FROM chat_messages WHERE role = 'user' ORDER BY id LIMIT 1"
    ).fetchone()
    title = " ".join((first["content"] if first else "Chat").split())[:48] or "Chat"
    chat_id = conn.execute("INSERT INTO chats (title) VALUES (?)", (title,)).lastrowid
    conn.execute("UPDATE chat_messages SET chat_id = ? WHERE chat_id IS NULL", (chat_id,))
    conn.execute(
        "INSERT INTO settings(key, value) VALUES('active_chat_id', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(chat_id),),
    )
    conn.commit()
