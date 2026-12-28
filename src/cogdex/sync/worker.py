import logging
import os
import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from cogdex.config import Settings, get_settings
from cogdex.db.connection import Database
from cogdex.inference.ollama import OllamaError
from cogdex.memory.episodic import EpisodicMemory
from cogdex.memory.semantic import (
    EXCLUDED_DIR_NAMES,
    EngineRejectedText,
    NoReadableText,
    PasswordRequired,
    SemanticMemory,
    is_supported,
)

logger = logging.getLogger(__name__)

SYNC_DIR_KEY = "sync_dir"
SYNC_DIR_MISSING_KEY = "sync_dir_missing"
SYNC_PAUSED_KEY = "sync_paused"

# Documents someone would expect Cogdex to read, but it cannot. Anything else it
# does not support (code, music, archives) is ignored without a message.
UNREADABLE_SUFFIXES = {
    ".xls", ".xlsx", ".csv", ".numbers", ".ppt", ".pptx", ".key", ".pages", ".eml", ".msg",
}

# A file still being copied or downloaded can look damaged. One that fails is read
# again once nothing has touched it for this long.
SETTLE_SECONDS = 3.0
SETTLE_LIMIT = 60.0


def _db(settings: Settings) -> Database:
    return Database(settings.resolved_db_path, embedding_dim=settings.embedding_dim)


def current_sync_dir(conn: sqlite3.Connection, settings: Settings) -> Path:
    """The folder the user picked in the app, else the configured default."""
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (SYNC_DIR_KEY,)).fetchone()
    return Path(row["value"]) if row and row["value"] else settings.sync_dir


def save_sync_dir(conn: sqlite3.Connection, path: Path) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SYNC_DIR_KEY, str(path)),
    )


class SyncPaused(Exception):
    """Documents were deleted while the folder was being read."""


def sync_paused(conn: sqlite3.Connection) -> bool:
    """True after someone deletes their documents, until they ask for the folder again."""
    row = conn.execute("SELECT 1 FROM settings WHERE key = ?", (SYNC_PAUSED_KEY,)).fetchone()
    return row is not None


def pause_sync(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, '1')", (SYNC_PAUSED_KEY,))


def resume_sync(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM settings WHERE key = ?", (SYNC_PAUSED_KEY,))


def _stop_if_paused(conn: sqlite3.Connection) -> None:
    """Call before committing what was read, so a deletion meanwhile wins."""
    if sync_paused(conn):
        conn.rollback()
        raise SyncPaused


def sync_dir_missing(conn: sqlite3.Connection) -> bool:
    """True while the watched folder is gone, or empty when it should not be."""
    row = conn.execute(
        "SELECT 1 FROM settings WHERE key = ?", (SYNC_DIR_MISSING_KEY,)
    ).fetchone()
    return row is not None


def _note_sync_dir(conn: sqlite3.Connection, *, missing: bool) -> None:
    if missing == sync_dir_missing(conn):
        return
    if missing:
        logger.warning("The sync folder is missing or empty; keeping its documents")
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, '1')", (SYNC_DIR_MISSING_KEY,)
        )
    else:
        conn.execute("DELETE FROM settings WHERE key = ?", (SYNC_DIR_MISSING_KEY,))


def _should_index(path: Path) -> bool:
    # Office lock files ("~$Passport.docx") and dotfiles share real suffixes but
    # are never documents; iCloud placeholders end in .icloud and are skipped too.
    name = path.name
    if name.startswith((".", "~$")):
        return False
    return is_supported(path)


def _is_unreadable_document(path: Path) -> bool:
    return (
        path.suffix.lower() in UNREADABLE_SUFFIXES
        and not path.name.startswith((".", "~$"))
        and not any(part in EXCLUDED_DIR_NAMES for part in path.parts)
    )


def enqueue(conn: sqlite3.Connection, path: Path, priority: int = 0) -> None:
    conn.execute(
        """
        INSERT INTO sync_jobs (path, status, priority)
        VALUES (?, 'pending', ?)
        ON CONFLICT(path) DO UPDATE SET
            status = 'pending',
            attempts = 0,
            last_error = NULL,
            updated_at = datetime('now')
        """,
        (str(path), priority),
    )


class SyncHandler(FileSystemEventHandler):
    """Turn file events into queued jobs; the worker decides what each one means."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _enqueue(self, path: Path, *, is_directory: bool) -> None:
        if not is_directory and not _should_index(path) and not _is_unreadable_document(path):
            return
        with _db(self.settings) as conn:
            if not sync_paused(conn):
                enqueue(conn, path)

    def on_created(self, event) -> None:
        self._enqueue(Path(event.src_path), is_directory=event.is_directory)

    def on_modified(self, event) -> None:
        # A folder's own "modified" event fires for every change inside it, and
        # those files get their own events.
        if not event.is_directory:
            self._enqueue(Path(event.src_path), is_directory=False)

    def on_deleted(self, event) -> None:
        self._enqueue(Path(event.src_path), is_directory=event.is_directory)

    def on_moved(self, event) -> None:
        # New name first: the worker must know it before it drops the old one.
        self._enqueue(Path(event.dest_path), is_directory=event.is_directory)
        self._enqueue(Path(event.src_path), is_directory=event.is_directory)


EVENTS_KEPT = 500


def _record(conn: sqlite3.Connection, kind: str, path: str, facts_removed: int = 0) -> None:
    cursor = conn.execute(
        "INSERT INTO sync_events (kind, path, facts_removed) VALUES (?, ?, ?)",
        (kind, path, facts_removed),
    )
    conn.execute("DELETE FROM sync_events WHERE id <= ?", ((cursor.lastrowid or 0) - EVENTS_KEPT,))


def _ingest(
    conn: sqlite3.Connection, semantic: SemanticMemory, path: Path, *, reread: bool = False
) -> None:
    known = conn.execute("SELECT 1 FROM documents WHERE path = ?", (str(path),)).fetchone()
    try:
        chunks = semantic.ingest_file(path, reread=reread)
    except (OllamaError, sqlite3.OperationalError):
        raise
    except Exception:
        if not _wait_until_settled(path):
            raise
        chunks = semantic.ingest_file(path, reread=reread)
    # Zero chunks means the text was unchanged (a save without edits); not news.
    if chunks and not (known and reread):
        _record(conn, "updated" if known else "added", str(path))


def _wait_until_settled(path: Path) -> bool:
    """Wait for a file that was just written to stop changing. False if it already had."""
    waited = False
    deadline = time.monotonic() + SETTLE_LIMIT
    while time.monotonic() < deadline:
        # ctime, because Finder keeps the original's modification time on a copy.
        remaining = SETTLE_SECONDS - (time.time() - path.stat().st_ctime)
        if remaining <= 0:
            break
        waited = True
        time.sleep(min(remaining, SETTLE_SECONDS) + 0.05)
    return waited


def skip_reason(path: Path, exc: Exception | None = None) -> str:
    """Why a file was not read, to follow "Couldn't read Tax.pdf: "."""
    if exc is None:
        return f"Cogdex can't open {path.suffix.lower()} files yet"
    if isinstance(exc, PasswordRequired):
        return "it needs a password"
    if isinstance(exc, NoReadableText):
        return "no readable text was found"
    if isinstance(exc, EngineRejectedText):
        return "the assistant can't process its text"
    if isinstance(exc, PermissionError):
        return "macOS did not allow access"
    return "it may be damaged"


def _record_skip(conn: sqlite3.Connection, path: Path, reason: str) -> None:
    """Remember a file that was not read. Only news is announced, not every rescan."""
    if not path.exists():
        return
    known = conn.execute(
        "SELECT reason FROM skipped_files WHERE path = ?", (str(path),)
    ).fetchone()
    if known and known[0] == reason:
        return
    conn.execute(
        "INSERT INTO skipped_files (path, reason) VALUES (?, ?) "
        "ON CONFLICT(path) DO UPDATE SET reason = excluded.reason, created_at = datetime('now')",
        (str(path), reason),
    )
    _record(conn, "skipped", str(path))


def _forget_missing_skips(conn: sqlite3.Connection) -> None:
    for row in conn.execute("SELECT path FROM skipped_files").fetchall():
        if not Path(row[0]).exists():
            conn.execute("DELETE FROM skipped_files WHERE path = ?", (row[0],))


def skipped_files(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT path, reason, created_at FROM skipped_files ORDER BY created_at DESC, path"
    ).fetchall()
    return [dict(row) for row in rows]


def _is_gone(path: Path) -> bool:
    """True only when the file is known not to exist. Not being allowed to look is not that."""
    try:
        path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False
    return False


def _is_offloaded(path: Path) -> bool:
    """True when iCloud moved the file off this Mac to save space, leaving a stand-in."""
    return path.with_name(f".{path.name}.icloud").exists()


def _remove(conn: sqlite3.Connection, semantic: SemanticMemory, path: Path) -> None:
    memory = EpisodicMemory(conn)
    for removed in semantic.indexed_under(path):
        if _is_offloaded(Path(removed)):
            continue
        same = semantic.same_document(removed)
        if same:
            # Renamed, moved, or one of two copies: the document is still here.
            semantic.move_details(removed, same)
        # Per file, so the app can say "Removed Passport.pdf and 6 saved details".
        facts = memory.forget_from_documents([removed])
        semantic.remove_path(Path(removed))
        _record(conn, "removed", removed, facts)


def recent_events(conn: sqlite3.Connection, after: int) -> list[dict]:
    rows = conn.execute(
        "SELECT e.id, e.kind, e.path, e.facts_removed, e.created_at, s.reason"
        " FROM sync_events e LEFT JOIN skipped_files s"
        " ON e.kind = 'skipped' AND s.path = e.path"
        " WHERE e.id > ? AND (e.kind != 'skipped' OR s.path IS NOT NULL) ORDER BY e.id",
        (after,),
    ).fetchall()
    return [dict(row) for row in rows]


def latest_event_id(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COALESCE(MAX(id), 0) FROM sync_events").fetchone()[0]


def _mtime_utc(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).strftime("%Y-%m-%d %H:%M:%S")


def _files_in(folder: Path) -> tuple[set[Path], list[Path]]:
    """Every file under ``folder``, and the subfolders that could not be read."""
    unreadable: list[Path] = []
    files = {
        Path(root, name)
        for root, _, names in os.walk(
            folder, onerror=lambda exc: unreadable.append(Path(exc.filename))
        )
        for name in names
    }
    return {p for p in files if os.path.isfile(p)}, unreadable


def reconcile(
    conn: sqlite3.Connection, settings: Settings, folder: Path, *, reread: bool = False
) -> int:
    """Bring the index in line with ``folder``: add new and changed files, drop missing ones.

    Unchanged files are skipped by modification time, because re-reading means
    OCR and embedding every scan again just to learn nothing changed. ``reread``
    does that anyway.

    When the watched folder itself is gone or empty, nothing is dropped. Someone
    moved it, or unplugged its disk; that is not a request to forget everything.
    """
    semantic = SemanticMemory(conn, settings)
    indexed = semantic.indexed_under(folder)
    if folder.is_dir():
        # A folder macOS has not allowed looks empty. This raises instead.
        os.listdir(folder)
    files, unreadable = _files_in(folder)
    on_disk = {p for p in files if _should_index(p)}
    if folder == current_sync_dir(conn, settings):
        missing_root = not folder.is_dir() or bool(indexed and not on_disk)
        _note_sync_dir(conn, missing=missing_root)
        conn.commit()
        if missing_root:
            return 0
    for path in sorted(p for p in files if _is_unreadable_document(p)):
        _record_skip(conn, path, skip_reason(path))
    _forget_missing_skips(conn)
    _stop_if_paused(conn)
    conn.commit()

    changed = 0
    for path in sorted(on_disk):
        indexed_at = indexed.get(str(path))
        # Not "<=": an edit in the same second as the read may have come after it.
        if not reread and indexed_at is not None and _mtime_utc(path) < indexed_at:
            continue
        try:
            _ingest(conn, semantic, path, reread=reread)
        except (OllamaError, sqlite3.OperationalError):
            raise
        except Exception as exc:  # noqa: BLE001 — one unreadable file must not stop the folder
            logger.info("Skipped %s: %s", path.name, exc)
            conn.rollback()
            _record_skip(conn, path, skip_reason(path, exc))
        _stop_if_paused(conn)
        conn.commit()
        changed += 1

    for missing in set(indexed) - {str(p) for p in on_disk}:
        if any(blocked in Path(missing).parents for blocked in unreadable):
            continue
        _remove(conn, semantic, Path(missing))
        changed += 1
    if folder == current_sync_dir(conn, settings):
        _follow_moved_folder(conn, semantic)
    _stop_if_paused(conn)
    conn.commit()
    return changed


def _follow_moved_folder(conn: sqlite3.Connection, semantic: SemanticMemory) -> None:
    """Drop entries for files that are gone but indexed again somewhere else.

    After someone moves the folder and picks its new place, every document is
    listed twice and its details belong to the old address.
    """
    for (path,) in conn.execute("SELECT path FROM documents").fetchall():
        if _is_gone(Path(path)) and semantic.same_document(path):
            _remove(conn, semantic, Path(path))


def reread_all(conn: sqlite3.Connection, settings: Settings) -> tuple[int, int]:
    """Read every document again. Returns how many documents and chunks there are.

    One that cannot be read now (a disk that is not connected, a damaged file)
    keeps what was read before.
    """
    folder = current_sync_dir(conn, settings)
    reconcile(conn, settings, folder, reread=True)
    if sync_dir_missing(conn) or not folder.is_dir():
        raise FileNotFoundError(
            "Cogdex can’t find the documents in your Cogdex folder. Nothing was changed."
        )
    semantic = SemanticMemory(conn, settings)
    inside = semantic.indexed_under(folder)
    for (path,) in conn.execute("SELECT path FROM documents").fetchall():
        if path in inside or not os.path.isfile(path):
            continue
        try:
            _ingest(conn, semantic, Path(path), reread=True)
        except (OllamaError, sqlite3.OperationalError):
            raise
        except Exception as exc:  # noqa: BLE001 — the earlier reading stays
            logger.info("Kept the earlier reading of a file: %s", type(exc).__name__)
            conn.rollback()
        _stop_if_paused(conn)
        conn.commit()
    documents = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    return documents, conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]


def _next_jobs(conn: sqlite3.Connection, batch_size: int) -> list[sqlite3.Row]:
    """The next jobs to run: paths that exist first, removals after all of those.

    A rename queues both names. If the old one went first, the details saved from
    it would be deleted before the new name was known.
    """
    rows = conn.execute(
        """
        SELECT id, path FROM sync_jobs
        WHERE status = 'pending'
        ORDER BY priority DESC, updated_at ASC, id ASC
        """
    ).fetchall()
    # sorted() is stable, so each group keeps the order above.
    return sorted(rows, key=lambda row: not os.path.exists(row["path"]))[:batch_size]


def process_pending_jobs(conn: sqlite3.Connection, settings: Settings, batch_size: int = 10) -> int:
    if sync_paused(conn):
        return 0
    semantic = SemanticMemory(conn, settings)
    root = current_sync_dir(conn, settings)

    processed = 0
    for row in _next_jobs(conn, batch_size):
        job_id, path = row["id"], Path(row["path"])
        conn.execute(
            "UPDATE sync_jobs SET status = 'processing', updated_at = datetime('now') WHERE id = ?",
            (job_id,),
        )
        conn.commit()
        try:
            if os.path.isdir(path):
                reconcile(conn, settings, path)
            elif os.path.isfile(path):
                if _should_index(path):
                    _ingest(conn, semantic, path)
                elif _is_unreadable_document(path):
                    _record_skip(conn, path, skip_reason(path))
            elif (path == root or root in path.parents) and not root.is_dir():
                _note_sync_dir(conn, missing=True)
            elif _is_gone(path):
                # Gone: deleted, or the old name of a move. Covers a whole folder too.
                _remove(conn, semantic, path)
                _forget_missing_skips(conn)
            _stop_if_paused(conn)
            # Still 'processing', or it changed again meanwhile and must run again.
            conn.execute(
                "UPDATE sync_jobs SET status = 'done', updated_at = datetime('now')"
                " WHERE id = ? AND status = 'processing'",
                (job_id,),
            )
            processed += 1
        except SyncPaused:
            return processed
        except (OllamaError, sqlite3.OperationalError) as exc:
            if isinstance(exc, sqlite3.OperationalError) and "locked" not in str(exc):
                raise
            # The private engine is still starting, or a manual Ingest or Rebuild
            # holds the write lock. Put the job back rather than marking a
            # perfectly good document as failed.
            conn.rollback()
            conn.execute(
                "UPDATE sync_jobs SET status = 'pending', updated_at = datetime('now') WHERE id = ?",
                (job_id,),
            )
            conn.commit()
            raise
        except Exception as exc:  # noqa: BLE001 — queue worker captures per-job failures
            conn.rollback()
            if sync_paused(conn):
                return processed
            if os.path.isfile(path):
                _record_skip(conn, path, skip_reason(path, exc))
            conn.execute(
                """
                UPDATE sync_jobs
                SET status = 'error', attempts = attempts + 1, last_error = ?, updated_at = datetime('now')
                WHERE id = ? AND status = 'processing'
                """,
                (str(exc), job_id),
            )
        conn.commit()
    return processed


class FolderWatcher:
    """Keeps the index in step with one folder while the server runs."""

    def __init__(self, settings: Settings, poll_interval: float = 2.0) -> None:
        self.settings = settings
        self.poll_interval = poll_interval
        self.folder: Path | None = None
        self._observer: Observer | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._watched: tuple[int, int] | None = None

    def start(self, folder: Path) -> None:
        """Begin in the background, once macOS lets this app read ``folder``.

        The first read of ~/Documents waits for the user to answer a permission
        prompt. The file watcher holds Python's global lock during that wait, which
        froze the whole server until the app gave up on it. listdir waits without it.
        """
        self._thread = threading.Thread(
            target=self._begin, args=(folder,), name="cogdex-sync", daemon=True
        )
        self._thread.start()

    def _begin(self, folder: Path) -> None:
        # A folder picked in Setup meanwhile sets self.folder and takes over.
        while self.folder is None and not self._stop.is_set():
            try:
                if folder.is_dir():
                    os.listdir(folder)
            except OSError:
                # Denied is not empty: queueing a scan now could drop every document.
                logger.warning("Cannot read %s yet; waiting for permission", folder)
                self._stop.wait(5)
                continue
            if self.folder is None and not self._stop.is_set():
                try:
                    self.watch(folder)
                except Exception:
                    logger.exception("Could not start watching %s", folder)
            break
        self._run()

    def watch(self, folder: Path) -> None:
        """Watch ``folder`` instead of the current one, and catch up on its contents."""
        with self._lock:
            if self._observer is not None:
                self._observer.stop()
                self._observer.join(timeout=5)
                self._observer = None
            self.folder = folder
            self._watched = self._identity(folder)
            with _db(self.settings) as conn:
                # Jobs left over from a folder we no longer watch would re-add its files.
                conn.execute("DELETE FROM sync_jobs WHERE status IN ('pending', 'processing')")
                for row in skipped_files(conn):
                    if folder not in Path(row["path"]).parents:
                        conn.execute("DELETE FROM skipped_files WHERE path = ?", (row["path"],))
                if not sync_paused(conn):
                    enqueue(conn, folder, priority=1)
            if folder.is_dir():
                observer = Observer()
                observer.schedule(SyncHandler(self.settings), str(folder), recursive=True)
                observer.start()
                self._observer = observer
            else:
                logger.warning("Sync folder %s does not exist; not watching it", folder)
        self._wake.set()

    @staticmethod
    def _identity(folder: Path) -> tuple[int, int] | None:
        try:
            found = folder.stat()
        except OSError:
            return None
        return found.st_dev, found.st_ino

    def _follow_folder(self) -> None:
        """Start again when the folder returns or is replaced.

        The file watcher stops for good once its folder goes, so without this a
        disk plugged back in stayed unwatched until the next launch.
        """
        with self._lock:
            if self.folder is None:
                return
            now = self._identity(self.folder)
            if now == self._watched:
                return
            if now is not None:
                self.watch(self.folder)
                return
            self._watched = None
        with _db(self.settings) as conn:
            _note_sync_dir(conn, missing=True)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            if self._observer is not None:
                self._observer.stop()
                self._observer.join(timeout=5)
                self._observer = None
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _run(self) -> None:
        delay = self.poll_interval
        while not self._stop.is_set():
            try:
                self._follow_folder()
                with _db(self.settings) as conn:
                    while not self._stop.is_set() and process_pending_jobs(conn, self.settings):
                        pass
                delay = self.poll_interval
            except (OllamaError, sqlite3.OperationalError):
                delay = min(max(delay * 2, 5.0), 60.0)
            except Exception:
                logger.exception("Sync worker failed; retrying")
                delay = 10.0
            self._wake.wait(delay)
            self._wake.clear()


def run_sync_worker(settings: Settings | None = None, poll_interval: float = 2.0) -> None:
    settings = settings or get_settings()
    settings.ensure_dirs()
    with _db(settings) as conn:
        folder = current_sync_dir(conn, settings)
        resume_sync(conn)

    watcher = FolderWatcher(settings, poll_interval)
    watcher.start(folder)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        watcher.stop()
