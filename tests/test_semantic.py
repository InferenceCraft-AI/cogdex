import subprocess
import sys
from pathlib import Path

import pytest
from sqlite_vec import serialize_float32

from cogdex.config import Settings
from cogdex.db.connection import Database, connect, init_schema
from cogdex.memory.semantic import (
    SemanticMemory,
    _fts_query,
    format_for_embedding,
    identity_score,
    is_supported,
    person_tokens,
)


class FakeSemanticMemory(SemanticMemory):
    def __init__(self) -> None:
        pass


def test_heic_is_converted_before_it_is_read(tmp_path: Path) -> None:
    from PIL import Image

    from cogdex.memory.semantic import HEIC_SUFFIXES, SUPPORTED_SUFFIXES, _prepare_image

    assert HEIC_SUFFIXES <= SUPPORTED_SUFFIXES
    png = tmp_path / "card.png"
    Image.new("RGB", (8, 8), (255, 0, 0)).save(png)
    heic = tmp_path / "card.heic"
    result = subprocess.run(
        ["/usr/bin/sips", "-s", "format", "heic", str(png), "--out", str(heic)],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0 or not heic.is_file():
        pytest.skip("this Mac cannot write a HEIC file")
    prepared, cleanup = _prepare_image(heic)
    try:
        assert prepared.suffix == ".jpg"
        assert Image.open(prepared).size == (8, 8)
    finally:
        if cleanup is not None:
            cleanup.unlink(missing_ok=True)


def test_chunk_text_overlap() -> None:
    mem = FakeSemanticMemory()
    mem.settings = type("S", (), {"chunk_size": 10, "chunk_overlap": 2})()
    text = "abcdefghijklmnopqrstuvwxyz"
    chunks = mem.chunk_text(text)
    assert len(chunks) > 1
    assert chunks[0] == "abcdefghij"


def test_read_pdf_falls_back_to_ocr(monkeypatch, tmp_path: Path) -> None:
    mem = FakeSemanticMemory()

    class FakePage:
        text = ""
        has_images = False

    class FakeDoc:
        def __iter__(self):
            yield FakePage()

        def close(self) -> None:
            pass

    monkeypatch.setattr(mem, "_open_pdf", lambda _path: FakeDoc())
    monkeypatch.setattr(mem, "_pdf_page_text", lambda page: page.text)
    monkeypatch.setattr(mem, "_pdf_page_has_images", lambda page: page.has_images)
    mem._ocr_page = lambda _page: "passport holder name"  # type: ignore[method-assign]
    assert mem._read_pdf(tmp_path / "scan.pdf") == "passport holder name"


def test_read_pdf_ocrs_when_text_layer_is_junk(monkeypatch, tmp_path: Path) -> None:
    """Image-backed PDFs with a tiny junk text layer (e.g. 'Feedback') must OCR."""
    mem = FakeSemanticMemory()

    class FakePage:
        text = "Feedback"
        has_images = True

    class FakeDoc:
        def __iter__(self):
            yield FakePage()

        def close(self) -> None:
            pass

    monkeypatch.setattr(mem, "_open_pdf", lambda _path: FakeDoc())
    monkeypatch.setattr(mem, "_pdf_page_text", lambda page: page.text)
    monkeypatch.setattr(mem, "_pdf_page_has_images", lambda page: page.has_images)
    mem._ocr_page = lambda _page: "Member ID 123456789 Aetna"  # type: ignore[method-assign]
    assert mem._read_pdf(tmp_path / "card.pdf") == "Member ID 123456789 Aetna"


def _minimal_text_pdf(text: str) -> bytes:
    """Build a one-page PDF with a real text layer and correct xref offsets."""
    stream = f"BT /F1 18 Tf 20 80 Td ({text}) Tj ET\n".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] "
            b"/Contents 4 0 R /Resources<< /Font<< /F1 5 0 R >> >> >>"
        ),
        b"<< /Length %d >>stream\n" % len(stream) + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.1\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj".encode() + obj + b"endobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


def test_read_pdf_extracts_a_real_text_layer(tmp_path: Path) -> None:
    path = tmp_path / "note.pdf"
    path.write_bytes(_minimal_text_pdf("Passport number A47291836"))
    text = FakeSemanticMemory()._read_pdf(path)
    assert "A47291836" in text


def _make_document(tmp_path: Path, fmt: str, body: str) -> Path:
    """Build a real Word/RTF/ODT file by round-tripping plain text through textutil."""
    source = tmp_path / f"source_{fmt}.txt"
    source.write_text(body)
    out = tmp_path / f"sample.{fmt}"
    subprocess.run(
        ["/usr/bin/textutil", "-convert", fmt, "-output", str(out), str(source)],
        check=True,
        capture_output=True,
    )
    return out


@pytest.mark.skipif(sys.platform != "darwin", reason="textutil is macOS only")
@pytest.mark.parametrize("fmt", ["doc", "docx", "rtf", "odt"])
def test_reads_word_and_rtf_documents(tmp_path: Path, fmt: str) -> None:
    body = "Quarterly review for Dylan Walter. Renewal due 19/05/2027."
    path = _make_document(tmp_path, fmt, body)

    text = FakeSemanticMemory().read_text(path)

    assert "Dylan Walter" in text
    assert "19/05/2027" in text


def test_empty_document_reports_missing_text_layer(tmp_path: Path) -> None:
    """A Word file with no text must fail with advice, not index an empty chunk."""
    doc = tmp_path / "empty.docx"
    doc.write_bytes(b"placeholder")

    mem = SemanticMemory(conn=None, settings=Settings())
    mem._read_via_textutil = lambda _path: ""  # type: ignore[method-assign]

    with pytest.raises(ValueError, match="No extractable text in empty.docx"):
        mem.ingest_file(doc)


def test_textutil_error_is_not_indexed_as_content(monkeypatch, tmp_path: Path) -> None:
    """textutil writes failures to stdout and exits 0; they must not become chunks."""
    doc = tmp_path / "memo.docx"
    doc.write_bytes(b"placeholder")
    complaint = b"Error reading memo.docx.  The file doesn't exist."

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_a, **_k: subprocess.CompletedProcess([], 0, complaint, b""),
    )
    with pytest.raises(ValueError, match="Error reading memo.docx"):
        FakeSemanticMemory().read_text(doc)


def test_missing_textutil_raises_runtimeerror(monkeypatch, tmp_path: Path) -> None:
    doc = tmp_path / "memo.doc"
    doc.write_bytes(b"placeholder")

    def boom(*_args, **_kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", boom)
    with pytest.raises(RuntimeError, match="textutil"):
        FakeSemanticMemory().read_text(doc)


def test_word_suffixes_are_supported() -> None:
    for suffix in (".doc", ".docx", ".rtf", ".odt"):
        assert is_supported(Path(f"/tmp/memo{suffix}"))
    assert not is_supported(Path("/tmp/archive.zip"))


def test_person_tokens_strip_possessives() -> None:
    assert person_tokens("when is dylans birthday") == ["dylans", "dylan"]
    assert person_tokens("whats Kevin passport number") == ["kevin"]
    assert "birthday" not in person_tokens("Felix birthday")


def test_identity_score_prefers_given_name_over_surname() -> None:
    dad = "Full name: DYLAN WALTER HAYES\nGiven names: DYLAN WALTER\nSurname: HAYES"
    child = "Full name: FELIX DYLAN\nGiven names: FELIX\nSurname: DYLAN"
    assert identity_score(dad, ["dylan"]) >= 3
    assert identity_score(child, ["dylan"]) < 3
    assert identity_score(child, ["felix"]) >= 3


def test_search_prefers_primary_identity_over_shared_surname(tmp_path: Path) -> None:
    """Filenames are intentionally anonymous — ranking must use chunk text only."""
    dim = 8
    db_path = tmp_path / "names.db"
    (tmp_path / "sync").mkdir()
    dad_txt = tmp_path / "sync" / "scan_a.txt"
    child_txt = tmp_path / "sync" / "scan_b.txt"
    dad_txt.write_text(
        "PASSPORT DETAILS\n"
        "Full name: DYLAN WALTER HAYES\n"
        "Given names: DYLAN WALTER\n"
        "Surname: HAYES\n"
        "Date of birth: 1985-09-05\n"
    )
    child_txt.write_text(
        "PASSPORT DETAILS\n"
        "Full name: FELIX DYLAN\n"
        "Given names: FELIX\n"
        "Surname: DYLAN\n"
        "Date of birth: 2021-10-28\n"
    )

    with Database(db_path, embedding_dim=dim) as conn:
        mem = SemanticMemory(conn, Settings(embedding_dim=dim, retrieval_max_distance=2.0))
        mem.embed = lambda texts: [[0.1] * dim for _ in texts]  # type: ignore[method-assign]
        mem.ingest_file(dad_txt)
        mem.embed = lambda texts: [[0.9] * dim for _ in texts]  # type: ignore[method-assign]
        mem.ingest_file(child_txt)
        # Vector search alone would prefer the child; identity ranking must override.
        mem.embed = lambda texts: [[0.9] * dim for _ in texts]  # type: ignore[method-assign]

        hits = mem.search("when is dylans birthday", k=3)
        assert hits
        assert all("1985-09-05" in hit["content"] for hit in hits)
        assert not any("2021-10-28" in hit["content"] for hit in hits)


def test_marriage_record_is_kept_when_the_question_names_both_people(tmp_path: Path) -> None:
    """A certificate filed by the event, not by a person's name, must still be retrieved."""
    dim = 8
    db_path = tmp_path / "names.db"
    passport = tmp_path / "Maya_Passport.txt"
    certificate = tmp_path / "Marriage Certificate.txt"
    passport.write_text(
        "PASSPORT DETAILS\nFull name: MAYA RIVERA\nGiven names: MAYA\n"
        "Surname: RIVERA\nDate of birth: 1988-05-02\n"
    )
    certificate.write_text(
        "CERTIFICATE OF REGISTRATION OF MARRIAGE\n"
        "MAYA RIVERA and SAM RIVERA have declared that their marriage "
        "has been solemnized on 14/06/2019 at Riverside.\n"
    )

    with Database(db_path, embedding_dim=dim) as conn:
        mem = SemanticMemory(conn, Settings(embedding_dim=dim, retrieval_max_distance=2.0))
        mem.embed = lambda texts: [[0.2] * dim for _ in texts]  # type: ignore[method-assign]
        mem.ingest_file(passport)
        mem.ingest_file(certificate)

        hits = mem.search("when did maya sam get married", k=4)
        assert any("solemnized on 14/06/2019" in hit["content"] for hit in hits)

        birthdays = mem.search("when is mayas birthday", k=3)
        assert birthdays
        assert all("1988-05-02" in hit["content"] for hit in birthdays)


def test_issued_does_not_pull_in_everyone_elses_passport(tmp_path: Path) -> None:
    """'Issued' is on the person's own passport, so other people's copies stay out."""
    dim = 8
    db_path = tmp_path / "issued.db"
    sam = tmp_path / "Sam_Passport.txt"
    sam.write_text(
        "PASSPORT\nGiven names: SAM\nSurname: RIVERA\n"
        "Date of issue  18 MAY 2020\nPassport No. B63018427\n"
    )
    for name, issued in (
        ("Maya_Passport.txt", "15 MAR 2017"),
        ("Ava_Passport.txt", "21 APR 2019"),
        ("Leo_Passport.txt", "09 MAR 2022"),
    ):
        (tmp_path / name).write_text(
            f"PASSPORT\nGiven names: {name.split('_')[0].upper()}\nDate of issue  {issued}\n"
        )

    with Database(db_path, embedding_dim=dim) as conn:
        mem = SemanticMemory(conn, Settings(embedding_dim=dim, retrieval_max_distance=2.0))
        mem.embed = lambda texts: [[0.2] * dim for _ in texts]  # type: ignore[method-assign]
        for path in sorted(tmp_path.glob("*Passport.txt")):
            mem.ingest_file(path)

        hits = mem.search("when was sam's passport issued", k=2)
        assert any("18 MAY 2020" in hit["content"] for hit in hits)
        assert not any("15 MAR 2017" in hit["content"] for hit in hits)


def test_any_record_survives_the_name_filter_when_the_question_is_about_it(tmp_path: Path) -> None:
    """The same rule as a marriage certificate, for a document the code has never heard of."""
    dim = 8
    db_path = tmp_path / "lease.db"
    passport = tmp_path / "Maya_Passport.txt"
    lease = tmp_path / "Riverside_Lease.txt"
    passport.write_text(
        "PASSPORT DETAILS\nFull name: MAYA RIVERA\nGiven names: MAYA\nDate of birth: 1988-05-02\n"
    )
    lease.write_text("Tenant MAYA RIVERA\nPremises Riverside\nMonthly rent 2100\n")

    with Database(db_path, embedding_dim=dim) as conn:
        mem = SemanticMemory(conn, Settings(embedding_dim=dim, retrieval_max_distance=2.0))
        mem.embed = lambda texts: [[0.2] * dim for _ in texts]  # type: ignore[method-assign]
        mem.ingest_file(passport)
        mem.ingest_file(lease)

        hits = mem.search("what is mayas rent", k=4)
        assert any("Monthly rent 2100" in hit["content"] for hit in hits)


def test_fts_query_drops_stopwords_that_match_everything() -> None:
    q = _fts_query("help compose an email for a broken water bottle to support")
    assert "for" not in q
    assert "to" not in q
    assert '"support"' in q
    assert '"bottle"' in q
    assert _fts_query("a to an") == ""
    assert _fts_query("N1234567") == '"N1234567"'


def test_vector_search_drops_distant_neighbours() -> None:
    """Off-topic questions must not fill the prompt with unrelated top-k chunks."""
    mem = FakeSemanticMemory()
    mem.settings = Settings(retrieval_max_distance=0.90, embedding_dim=8)
    mem.embed = lambda texts: [[0.0] * 8]  # type: ignore[method-assign]

    class _Rows:
        def fetchall(self):
            return [
                {
                    "rowid": 1,
                    "content": "near",
                    "source_path": "/a.pdf",
                    "chunk_index": 0,
                    "distance": 0.40,
                },
                {
                    "rowid": 2,
                    "content": "far",
                    "source_path": "/b.pdf",
                    "chunk_index": 0,
                    "distance": 0.96,
                },
            ]

    mem.conn = type("C", (), {"execute": lambda *_a, **_k: _Rows()})()
    hits = mem._by_vector("anything", 10)
    assert [hit["content"] for hit in hits] == ["near"]


def test_ingest_serializes_embeddings(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    doc = tmp_path / "note.txt"
    doc.write_text("hello cogdex memory indexing")
    dim = 768

    with Database(db_path, embedding_dim=dim) as conn:
        mem = SemanticMemory(conn, Settings(embedding_dim=dim))
        mem.embed = lambda texts: [[0.1] * dim for _ in texts]  # type: ignore[method-assign]
        count = mem.ingest_file(doc)
        assert count >= 1
        row = conn.execute("SELECT content FROM chunks LIMIT 1").fetchone()
        assert row is not None
        assert "hello" in row["content"]

        hits = conn.execute(
            """
            SELECT content FROM chunks
            WHERE embedding MATCH ?
            ORDER BY distance
            LIMIT 1
            """,
            (serialize_float32([0.1] * dim),),
        ).fetchall()
        assert hits


def test_open_does_not_hold_write_lock(tmp_path: Path) -> None:
    """A long-lived reader (the chat REPL) must not block other writers."""
    db_path = tmp_path / "lock.db"
    dim = Settings().embedding_dim

    with Database(db_path, embedding_dim=dim) as long_lived:
        with Database(db_path, embedding_dim=dim) as other:
            other.execute(
                "INSERT INTO facts(subject, predicate, object) VALUES ('a', 'b', 'c')"
            )
        assert long_lived.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 1


def test_schema_recreates_on_dim_change(tmp_path: Path) -> None:
    db_path = tmp_path / "migrate.db"
    conn = connect(db_path)
    init_schema(conn, embedding_dim=384)
    conn.execute(
        "INSERT INTO documents(path, content_hash) VALUES (?, ?)",
        ("/tmp/a.txt", "abc"),
    )
    conn.commit()

    init_schema(conn, embedding_dim=768)
    sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'chunks'"
    ).fetchone()[0]
    assert "float[768]" in sql
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
    conn.close()


def test_identity_reads_ocr_labels_without_colons() -> None:
    certificate = "CERTIFICATE OF BIRTH\nName  Ava Grace Rivera\nSex  Female"
    assert identity_score(certificate, ["ava"]) >= 3
    assert identity_score("Surname  RIVERA\nGiven Name  LEO", ["leo"]) >= 3


def test_identity_does_not_treat_may_as_maya() -> None:
    glasses = "Patient: Maya Elena Rivera\nOD: -1.25\nOS: -1.50\n"
    assert identity_score(glasses, ["may"]) < 3
    assert identity_score(glasses, ["maya"], "/x/78_Glasses_Prescription_Maya.txt") >= 3


def test_identity_counts_a_file_named_for_the_person() -> None:
    licence = "TEXAS\nDL 41827365\nFERNANDES\nLEO"
    assert identity_score(licence, ["leo"], "/x/Leo_Drivers_Licence.pdf") >= 3
    assert identity_score(licence, ["leo"], "/x/Scan_0042.pdf") < 3


def test_embedding_prefixes_match_the_model_family() -> None:
    assert format_for_embedding("passport", "nomic-embed-text", role="query") == (
        "search_query: passport"
    )
    assert format_for_embedding("passport", "nomic-embed-text", role="document") == (
        "search_document: passport"
    )
    assert format_for_embedding(
        "passport", "embeddinggemma-2:270m", role="query"
    ) == "task: search result | query: passport"
    assert format_for_embedding(
        "passport", "embeddinggemma-2:270m", role="document", title="Maya_Passport"
    ) == "title: Maya_Passport | text: passport"


def test_changing_the_embedding_model_clears_the_index(tmp_path: Path) -> None:
    db_path = tmp_path / "swap.db"
    sync = tmp_path / "sync"
    sync.mkdir()
    note = sync / "note.txt"
    note.write_text("PASSPORT\nGiven names: MAYA\n")
    with Database(db_path, embedding_dim=8) as conn:
        mem = SemanticMemory(
            conn, Settings(embedding_dim=8, embedding_model="embeddinggemma-2:270m")
        )
        mem.embed = lambda texts: [[0.1] * 8 for _ in texts]  # type: ignore[method-assign]
        mem.ingest_file(note)
        assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 1

    with Database(db_path, embedding_dim=8) as conn:
        # Same model and prompts: index stays.
        assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 1

    # Pretend the previous open recorded a different model.
    with Database(db_path, embedding_dim=8) as conn:
        conn.execute(
            "UPDATE settings SET value = 'nomic-embed-text' WHERE key = 'embedding_model'"
        )
        conn.commit()
    with Database(db_path, embedding_dim=8) as conn:
        assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
        assert (
            conn.execute(
                "SELECT value FROM settings WHERE key = 'embedding_model'"
            ).fetchone()[0]
            == "embeddinggemma-2:270m"
        )


def test_identity_splits_a_joined_name_in_the_filename() -> None:
    licence = "DRIVER LICENSE\n4d. DL: 41827365\nRIVERA\nLEO JAMES"
    assert identity_score(licence, ["leo"], "/x/LeoJames_Rivera_DriversLicence.pdf") >= 3
