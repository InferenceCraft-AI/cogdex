import os
import time
from pathlib import Path

import pytest

from cogdex.config import Settings
from cogdex.db.connection import Database, migrate_fact_sources
from cogdex.extract import ExtractedField
from cogdex.inference.ollama import OllamaError
from cogdex.memory.episodic import EpisodicMemory, Fact
from cogdex.memory.semantic import SemanticMemory
from cogdex.review import confirm, list_reviews
from cogdex.sync.worker import (
    FolderWatcher,
    current_sync_dir,
    enqueue,
    process_pending_jobs,
    recent_events,
    reconcile,
    save_sync_dir,
)

DIM = 8


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    settings = Settings(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "cogdex.db",
        sync_dir=tmp_path / "sync",
        embedding_dim=DIM,
    )
    settings.ensure_dirs()
    return settings


@pytest.fixture
def embedded(monkeypatch) -> list[str]:
    """Every text sent for embedding, so a test can tell what was re-read."""
    calls: list[str] = []

    def embed(_self, texts):
        calls.extend(texts)
        return [[0.1] * DIM for _ in texts]

    monkeypatch.setattr(SemanticMemory, "embed", embed)
    return calls


def _db(settings: Settings) -> Database:
    return Database(settings.resolved_db_path, embedding_dim=DIM)


def _indexed(settings: Settings) -> set[str]:
    with _db(settings) as conn:
        names = {Path(r["path"]).name for r in conn.execute("SELECT path FROM documents")}
        chunk_sources = {
            Path(r["source_path"]).name for r in conn.execute("SELECT source_path FROM chunks")
        }
    assert chunk_sources <= names, "chunks must not outlive their document"
    return names


def test_remove_path_takes_a_folder_but_not_its_lookalike_sibling(settings, embedded) -> None:
    tax = settings.sync_dir / "Tax"
    taxes = settings.sync_dir / "Taxes"
    tax.mkdir()
    taxes.mkdir()
    (tax / "w2.txt").write_text("wage statement")
    (taxes / "1099.txt").write_text("interest income")
    with _db(settings) as conn:
        SemanticMemory(conn, settings).ingest_path(settings.sync_dir)
        assert SemanticMemory(conn, settings).remove_path(tax) == 1

    assert _indexed(settings) == {"1099.txt"}


def test_reconcile_adds_new_skips_unchanged_and_drops_missing(settings, embedded) -> None:
    keep = settings.sync_dir / "keep.txt"
    gone = settings.sync_dir / "gone.txt"
    keep.write_text("passport renewal notes")
    gone.write_text("old insurance card")
    with _db(settings) as conn:
        reconcile(conn, settings, settings.sync_dir)
    assert _indexed(settings) == {"keep.txt", "gone.txt"}

    embedded.clear()
    gone.unlink()
    (settings.sync_dir / "new.txt").write_text("vaccination record")
    with _db(settings) as conn:
        reconcile(conn, settings, settings.sync_dir)

    assert _indexed(settings) == {"keep.txt", "new.txt"}
    assert embedded == ["title: new | text: vaccination record"], (
        "an unchanged file must not be read again"
    )


def test_reconcile_rereads_a_file_edited_while_cogdex_was_closed(settings, embedded) -> None:
    note = settings.sync_dir / "note.txt"
    note.write_text("blood type A")
    with _db(settings) as conn:
        reconcile(conn, settings, settings.sync_dir)

    note.write_text("blood type O positive")
    later = time.time() + 120
    os.utime(note, (later, later))
    with _db(settings) as conn:
        reconcile(conn, settings, settings.sync_dir)
        content = conn.execute("SELECT content FROM chunks").fetchone()["content"]
    assert content == "blood type O positive"


def test_reconcile_skips_office_lock_files_and_keeps_going(settings, embedded) -> None:
    (settings.sync_dir / "~$Passport.docx").write_bytes(b"\x00lock")
    (settings.sync_dir / "scan.pdf").write_bytes(b"not really a pdf")
    (settings.sync_dir / "real.txt").write_text("driver licence")
    with _db(settings) as conn:
        reconcile(conn, settings, settings.sync_dir)

    assert _indexed(settings) == {"real.txt"}


def test_deleted_and_moved_paths_leave_the_index(settings, embedded) -> None:
    old = settings.sync_dir / "Kevin"
    old.mkdir()
    (old / "passport.txt").write_text("passport N1234567")
    (settings.sync_dir / "card.txt").write_text("member id W123")
    with _db(settings) as conn:
        reconcile(conn, settings, settings.sync_dir)

    (settings.sync_dir / "card.txt").unlink()
    new = settings.sync_dir / "Family"
    old.rename(new)
    with _db(settings) as conn:
        for path in (settings.sync_dir / "card.txt", old, new):
            enqueue(conn, path)
        process_pending_jobs(conn, settings)
        documents = [r["path"] for r in conn.execute("SELECT path FROM documents")]

    assert documents == [str(new / "passport.txt")]


def test_changes_are_recorded_for_the_app_to_announce(settings, embedded) -> None:
    note = settings.sync_dir / "Kevin_Passport.txt"
    note.write_text("passport N1234567")
    with _db(settings) as conn:
        enqueue(conn, note)
        process_pending_jobs(conn, settings)

        enqueue(conn, note)  # saved again with no edits
        process_pending_jobs(conn, settings)

        note.write_text("passport N1234567, renewed")
        enqueue(conn, note)
        process_pending_jobs(conn, settings)

        note.unlink()
        enqueue(conn, note)
        process_pending_jobs(conn, settings)

        events = recent_events(conn, after=0)

    assert [(e["kind"], Path(e["path"]).name) for e in events] == [
        ("added", "Kevin_Passport.txt"),
        ("updated", "Kevin_Passport.txt"),
        ("removed", "Kevin_Passport.txt"),
    ]


MRZ = (
    "P<INDMARLOW<<KEVIN<<<<<<<<<<<<<<<<<<<<<<<<<<\n"
    "N1234567<7IND9203181F31061101234567890123<36"
)


def _confirmed_passport(conn, settings, name: str, who: str) -> None:
    passport = settings.sync_dir / name
    passport.write_text(f"{MRZ}\nScanned for {name}")
    SemanticMemory(conn, settings).ingest_file(passport)
    review = next(r for r in list_reviews(conn) if r.path == str(passport))
    confirm(conn, review.id, who, [ExtractedField("passport number", "N1234567")])


def test_deleting_a_file_forgets_what_was_saved_from_it(settings, embedded) -> None:
    with _db(settings) as conn:
        _confirmed_passport(conn, settings, "Kevin_Passport.txt", "Kevin")
        _confirmed_passport(conn, settings, "Priya_Passport.txt", "Priya")
        EpisodicMemory(conn).remember(Fact("Kevin", "fav color", "Orange"))

    (settings.sync_dir / "Kevin_Passport.txt").unlink()
    with _db(settings) as conn:
        enqueue(conn, settings.sync_dir / "Kevin_Passport.txt")
        process_pending_jobs(conn, settings)
        left = {(f["subject"], f["predicate"]) for f in EpisodicMemory(conn).recall()}
        removal = [e for e in recent_events(conn, after=0) if e["kind"] == "removed"]

    assert left == {("Kevin", "fav color"), ("Priya", "passport number")}, (
        "only the deleted passport's saved fields go; typed-in memory and other files stay"
    )
    assert [(Path(e["path"]).name, e["facts_removed"]) for e in removal] == [
        ("Kevin_Passport.txt", 1)
    ]


def test_facts_saved_before_document_links_are_still_forgotten(settings, embedded) -> None:
    with _db(settings) as conn:
        _confirmed_passport(conn, settings, "Kevin_Passport.txt", "Kevin")
        review_id = conn.execute("SELECT id FROM reviews").fetchone()["id"]
        conn.execute("UPDATE facts SET source_msg_id = ?", (f"review:{review_id}",))
        SemanticMemory(conn, settings).remove_path(settings.sync_dir / "Kevin_Passport.txt")
        assert EpisodicMemory(conn).recall() == []


def test_old_review_links_are_moved_onto_the_document(settings, embedded) -> None:
    with _db(settings) as conn:
        _confirmed_passport(conn, settings, "Kevin_Passport.txt", "Kevin")
        review_id = conn.execute("SELECT id FROM reviews").fetchone()["id"]
        conn.execute("UPDATE facts SET source_msg_id = ?", (f"review:{review_id}",))
        conn.commit()

        migrate_fact_sources(conn)
        sources = {r[0] for r in conn.execute("SELECT source_msg_id FROM facts")}
    assert sources == {f"doc:{settings.sync_dir / 'Kevin_Passport.txt'}"}


def test_engine_not_ready_puts_the_job_back(settings, monkeypatch) -> None:
    def down(_self, _texts):
        raise OllamaError("engine starting")

    monkeypatch.setattr(SemanticMemory, "embed", down)
    note = settings.sync_dir / "note.txt"
    note.write_text("hello")
    with _db(settings) as conn:
        enqueue(conn, note)
        with pytest.raises(OllamaError):
            process_pending_jobs(conn, settings)
        status = conn.execute("SELECT status FROM sync_jobs").fetchone()["status"]
    assert status == "pending"


def test_chosen_folder_is_remembered(settings, tmp_path) -> None:
    with _db(settings) as conn:
        assert current_sync_dir(conn, settings) == settings.sync_dir
        save_sync_dir(conn, tmp_path / "Records")
    with _db(settings) as conn:
        assert current_sync_dir(conn, settings) == tmp_path / "Records"


def _wait_for(check, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.2)
    return False


def test_live_watcher_follows_adds_and_deletes(settings, embedded) -> None:
    (settings.sync_dir / "before.txt").write_text("added while closed")
    watcher = FolderWatcher(settings, poll_interval=0.2)
    watcher.start(settings.sync_dir)
    try:
        assert _wait_for(lambda: _indexed(settings) == {"before.txt"})

        (settings.sync_dir / "dropped.txt").write_text("dropped in while open")
        assert _wait_for(lambda: "dropped.txt" in _indexed(settings))

        (settings.sync_dir / "before.txt").unlink()
        assert _wait_for(lambda: _indexed(settings) == {"dropped.txt"})
    finally:
        watcher.stop()


def test_a_folder_waiting_for_permission_does_not_block_or_drop_files(
    settings, embedded, monkeypatch
) -> None:
    """macOS holds the first read of ~/Documents until its prompt is answered."""
    import threading

    from cogdex.sync import worker

    asked, allowed, watched = threading.Event(), threading.Event(), threading.Event()
    answers = iter([PermissionError("denied"), None])

    def listdir(_folder):
        asked.set()
        allowed.wait(5)
        answer = next(answers)
        if answer:
            raise answer
        return []

    monkeypatch.setattr(worker.os, "listdir", listdir)
    watcher = FolderWatcher(settings, poll_interval=0.1)
    monkeypatch.setattr(watcher._stop, "wait", lambda _seconds: False)
    monkeypatch.setattr(watcher, "watch", lambda _folder: watched.set())
    watcher.start(settings.sync_dir)
    try:
        assert asked.wait(2)
        assert not watched.is_set()
        allowed.set()
        assert watched.wait(2)
    finally:
        watcher.stop()


def test_a_denied_folder_does_not_empty_the_index(settings, embedded) -> None:
    from cogdex.sync.worker import _db, reconcile

    note = settings.sync_dir / "note.txt"
    note.write_text("vaccination record")
    with _db(settings) as conn:
        reconcile(conn, settings, settings.sync_dir)
        before = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        assert before == 1
        settings.sync_dir.chmod(0)
        try:
            with pytest.raises(PermissionError):
                reconcile(conn, settings, settings.sync_dir)
        finally:
            settings.sync_dir.chmod(0o755)
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == before


def _locked_pdf(path: Path) -> None:
    """A PDF whose trailer asks for a password that nobody has."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
        b"<< /Filter /Standard /V 1 /R 2 /Length 40 /P -44 /O <" + b"11" * 32 + b"> /U <" + b"22" * 32 + b"> >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    ident = b"<" + b"33" * 16 + b">"
    out += b"trailer\n<< /Size 5 /Root 1 0 R /Encrypt 4 0 R /ID [" + ident + ident + b"] >>\n"
    path.write_bytes(out + b"startxref\n%d\n%%%%EOF\n" % start)


@pytest.fixture
def no_settling(monkeypatch) -> None:
    monkeypatch.setattr("cogdex.sync.worker.SETTLE_SECONDS", 0.0)


def _skips(conn) -> dict[str, str]:
    from cogdex.sync.worker import skipped_files

    return {Path(row["path"]).name: row["reason"] for row in skipped_files(conn)}


def test_files_that_cannot_be_read_are_reported_once(settings, embedded, no_settling) -> None:
    folder = settings.sync_dir
    _locked_pdf(folder / "Tax.pdf")
    (folder / "Broken.pdf").write_bytes(b"not a pdf")
    (folder / "Budget.numbers").write_bytes(b"PK")
    (folder / "Accounts.xlsx").write_bytes(b"PK")
    (folder / "Empty.txt").write_text("")
    (folder / "~$Budget.numbers").write_bytes(b"PK")
    (folder / "song.mp3").write_bytes(b"ID3")
    with _db(settings) as conn:
        reconcile(conn, settings, folder)
        assert _skips(conn) == {
            "Tax.pdf": "it needs a password",
            "Broken.pdf": "it may be damaged",
            "Budget.numbers": "Cogdex can't open .numbers files yet",
            "Accounts.xlsx": "it may be damaged",
            "Empty.txt": "no readable text was found",
        }
        events = recent_events(conn, after=0)
        assert {e["kind"] for e in events} == {"skipped"} and len(events) == 5
        assert all(e["reason"] for e in events)
        # The next launch scans again; the same files are not news twice.
        reconcile(conn, settings, folder)
        assert len(recent_events(conn, after=0)) == 5


def test_a_skipped_file_leaves_the_list_when_fixed_or_deleted(
    settings, embedded, no_settling
) -> None:
    note, tax = settings.sync_dir / "note.txt", settings.sync_dir / "Tax.pdf"
    note.write_text("")
    _locked_pdf(tax)
    with _db(settings) as conn:
        for path in (note, tax):
            enqueue(conn, path)
        process_pending_jobs(conn, settings)
        assert set(_skips(conn)) == {"note.txt", "Tax.pdf"}
        note.write_text("vaccination record")
        tax.unlink()
        for path in (note, tax):
            enqueue(conn, path)
        process_pending_jobs(conn, settings)
        assert _skips(conn) == {}


def test_a_file_still_being_copied_is_not_reported(settings, embedded, monkeypatch) -> None:
    import threading

    monkeypatch.setattr("cogdex.sync.worker.SETTLE_SECONDS", 0.6)
    path = settings.sync_dir / "Slow.txt"
    path.write_text("")
    writer = threading.Timer(0.3, path.write_text, args=("finished copying",))
    writer.start()
    with _db(settings) as conn:
        enqueue(conn, path)
        process_pending_jobs(conn, settings)
        assert _skips(conn) == {}
        assert [e["kind"] for e in recent_events(conn, after=0)] == ["added"]
    writer.join()


def _details(conn) -> dict[str, str]:
    """Where each saved detail came from, by its label."""
    return {
        r["predicate"]: Path(r["source_msg_id"].removeprefix("doc:")).name
        for r in conn.execute("SELECT predicate, source_msg_id FROM facts")
    }


@pytest.fixture
def passport(settings, embedded) -> Path:
    """One indexed passport with a confirmed detail."""
    with _db(settings) as conn:
        _confirmed_passport(conn, settings, "Kevin_Passport.txt", "Kevin")
    return settings.sync_dir / "Kevin_Passport.txt"


def test_renaming_a_file_keeps_its_saved_details(settings, passport) -> None:
    renamed = passport.with_name("Kevin passport 2031.txt")
    passport.rename(renamed)
    with _db(settings) as conn:
        enqueue(conn, passport)  # the old name is often reported first
        enqueue(conn, renamed)
        process_pending_jobs(conn, settings)
        process_pending_jobs(conn, settings)
        assert _details(conn) == {"passport number": renamed.name}
        assert list_reviews(conn) == [], "a rename must not ask to check the details again"
    assert _indexed(settings) == {renamed.name}


def test_a_rename_made_while_cogdex_was_closed_keeps_details(settings, passport) -> None:
    (settings.sync_dir / "Family").mkdir()
    moved = settings.sync_dir / "Family" / passport.name
    passport.rename(moved)
    with _db(settings) as conn:
        reconcile(conn, settings, settings.sync_dir)
        sources = {r[0] for r in conn.execute("SELECT source_msg_id FROM facts")}
    assert sources == {f"doc:{moved}"}


def test_moving_many_files_keeps_every_detail(settings, embedded) -> None:
    """More old names than one batch holds, all queued ahead of the new ones."""
    names = [f"P{n}.txt" for n in range(12)]
    with _db(settings) as conn:
        for n, name in enumerate(names):
            _confirmed_passport(conn, settings, name, f"Person {n}")
        new = settings.sync_dir / "Moved"
        new.mkdir()
        for name in names:
            enqueue(conn, settings.sync_dir / name)
        for name in names:
            (settings.sync_dir / name).rename(new / name)
            enqueue(conn, new / name)
        while process_pending_jobs(conn, settings):
            pass
        assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 12
    assert _indexed(settings) == set(names)


def test_a_missing_folder_does_not_empty_the_library(settings, passport) -> None:
    from cogdex.sync.worker import sync_dir_missing

    away = settings.sync_dir.with_name("unplugged")
    settings.sync_dir.rename(away)
    with _db(settings) as conn:
        for path in (passport, settings.sync_dir):
            enqueue(conn, path)
        process_pending_jobs(conn, settings)
        assert sync_dir_missing(conn)
        # Opening the app again recreates its default folder, empty.
        settings.ensure_dirs()
        reconcile(conn, settings, settings.sync_dir)
        assert sync_dir_missing(conn)
        assert _details(conn) == {"passport number": passport.name}
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1

        settings.sync_dir.rmdir()
        away.rename(settings.sync_dir)
        reconcile(conn, settings, settings.sync_dir)
        assert not sync_dir_missing(conn)


def test_choosing_the_moved_folder_brings_details_along(settings, passport, tmp_path) -> None:
    moved = tmp_path / "Records"
    settings.sync_dir.rename(moved)
    with _db(settings) as conn:
        save_sync_dir(conn, moved)
        reconcile(conn, settings, moved)
        paths = [r[0] for r in conn.execute("SELECT path FROM documents")]
        sources = {r[0] for r in conn.execute("SELECT source_msg_id FROM facts")}
    assert paths == [str(moved / passport.name)]
    assert sources == {f"doc:{moved / passport.name}"}


def test_an_unreadable_subfolder_keeps_its_documents(settings, embedded) -> None:
    private = settings.sync_dir / "Private"
    private.mkdir()
    (private / "will.txt").write_text("last will")
    (settings.sync_dir / "note.txt").write_text("note")
    with _db(settings) as conn:
        reconcile(conn, settings, settings.sync_dir)
        private.chmod(0)
        try:
            reconcile(conn, settings, settings.sync_dir)
        finally:
            private.chmod(0o755)
    assert _indexed(settings) == {"will.txt", "note.txt"}


def test_a_file_offloaded_to_icloud_is_not_deleted(settings, passport) -> None:
    (settings.sync_dir / "note.txt").write_text("note")
    passport.rename(passport.with_name(f".{passport.name}.icloud"))
    with _db(settings) as conn:
        enqueue(conn, passport)
        process_pending_jobs(conn, settings)
        reconcile(conn, settings, settings.sync_dir)
        assert _details(conn) == {"passport number": passport.name}


def test_an_edit_made_while_a_file_is_being_read_is_not_lost(settings, monkeypatch) -> None:
    note = settings.sync_dir / "note.txt"
    note.write_text("blood type A")
    edited = []

    def embed(_self, texts):
        if not edited:
            edited.append(True)
            note.write_text("blood type O")
            with _db(settings) as other:
                enqueue(other, note)
        return [[0.1] * DIM for _ in texts]

    monkeypatch.setattr(SemanticMemory, "embed", embed)
    with _db(settings) as conn:
        enqueue(conn, note)
        while process_pending_jobs(conn, settings):
            pass
        assert conn.execute("SELECT content FROM chunks").fetchone()[0] == "blood type O"


def test_the_watcher_picks_up_again_when_the_folder_returns(settings, embedded) -> None:
    (settings.sync_dir / "before.txt").write_text("before")
    away = settings.sync_dir.with_name("unplugged")
    watcher = FolderWatcher(settings, poll_interval=0.2)
    watcher.start(settings.sync_dir)
    try:
        assert _wait_for(lambda: _indexed(settings) == {"before.txt"})
        settings.sync_dir.rename(away)
        time.sleep(1.5)
        assert _indexed(settings) == {"before.txt"}
        away.rename(settings.sync_dir)
        time.sleep(1.0)
        (settings.sync_dir / "after.txt").write_text("after")
        assert _wait_for(lambda: _indexed(settings) == {"before.txt", "after.txt"})
    finally:
        watcher.stop()


@pytest.fixture
def picky_engine(monkeypatch) -> dict:
    """An engine that fails on some text, or on everything while it is down."""
    engine = {"down": False, "calls": [], "hiccups": 0}

    def embed(_self, texts):
        engine["calls"].append(len(texts))
        if engine["down"]:
            raise OllamaError("Cannot reach Ollama")
        if any("poison" in text for text in texts):
            raise OllamaError("Ollama error (500): unsupported value: NaN")
        if engine["hiccups"]:
            engine["hiccups"] -= 1
            raise OllamaError("Ollama request failed: disconnected")
        return [[0.1] * DIM for _ in texts]

    monkeypatch.setattr(SemanticMemory, "embed", embed)
    return engine


@pytest.mark.parametrize("whole_folder", [True, False])
def test_one_file_the_engine_rejects_does_not_hold_up_the_rest(
    settings, picky_engine, no_settling, whole_folder: bool
) -> None:
    gone = settings.sync_dir / "Deleted.txt"
    gone.write_text("old card")
    with _db(settings) as conn:
        SemanticMemory(conn, settings).ingest_file(gone)
        gone.unlink()
        for name, text in (("A_bad.txt", "poison"), ("B_good.txt", "fine")):
            (settings.sync_dir / name).write_text(text)
        names = [""] if whole_folder else ["A_bad.txt", "Deleted.txt", "B_good.txt"]
        for name in names:
            enqueue(conn, settings.sync_dir / name)
        while process_pending_jobs(conn, settings):
            pass
        assert _skips(conn) == {"A_bad.txt": "the assistant can't process its text"}
        assert not conn.execute(
            "SELECT 1 FROM sync_jobs WHERE status IN ('pending', 'processing')"
        ).fetchone()
    assert _indexed(settings) == {"B_good.txt"}, "the next file is read and the deletion happens"


def test_a_rejected_edit_keeps_the_earlier_reading(settings, picky_engine, no_settling) -> None:
    note = settings.sync_dir / "note.txt"
    note.write_text("blood type A")
    with _db(settings) as conn:
        enqueue(conn, note)
        process_pending_jobs(conn, settings)
        note.write_text("poison")
        enqueue(conn, note)
        process_pending_jobs(conn, settings)
        assert conn.execute("SELECT content FROM chunks").fetchone()[0] == "blood type A"


def test_an_engine_that_is_down_never_blames_the_file(settings, picky_engine) -> None:
    note = settings.sync_dir / "note.txt"
    note.write_text("fine")
    picky_engine["down"] = True
    with _db(settings) as conn:
        enqueue(conn, note)
        for _ in range(6):
            with pytest.raises(OllamaError):
                process_pending_jobs(conn, settings)
        assert _skips(conn) == {}
        picky_engine["down"] = False
        process_pending_jobs(conn, settings)
    assert _indexed(settings) == {"note.txt"}


def test_a_brief_engine_hiccup_is_retried(settings, picky_engine) -> None:
    note = settings.sync_dir / "note.txt"
    note.write_text("fine")
    picky_engine["hiccups"] = 1
    with _db(settings) as conn:
        enqueue(conn, note)
        process_pending_jobs(conn, settings)
        assert _skips(conn) == {}
    assert _indexed(settings) == {"note.txt"}


def test_a_long_document_is_sent_in_parts(settings, picky_engine) -> None:
    book = settings.sync_dir / "book.txt"
    book.write_text("\n\n".join(f"Clause {n}. " + "The tenant agrees. " * 40 for n in range(120)))
    with _db(settings) as conn:
        SemanticMemory(conn, settings).ingest_file(book)
        chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    assert sum(picky_engine["calls"]) == chunks > 50
    assert max(picky_engine["calls"]) <= 16
