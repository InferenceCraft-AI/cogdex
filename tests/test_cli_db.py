from cogdex.cli import _cell, _user_tables
from cogdex.config import Settings
from cogdex.db.connection import Database


def test_user_tables_hides_internals_and_shadows(tmp_path) -> None:
    with Database(tmp_path / "db.sqlite", embedding_dim=Settings().embedding_dim) as conn:
        tables = _user_tables(conn)

    assert "facts" in tables
    assert "documents" in tables
    assert "chunks" in tables
    # sqlite-vec creates chunks_* shadow tables that should stay hidden.
    assert not [name for name in tables if name.startswith("chunks_")]
    assert not [name for name in tables if name.startswith("sqlite_")]


def test_cell_formats_values() -> None:
    assert _cell(None) == ""
    assert _cell(b"1234") == "<4 bytes>"
    assert _cell("a\nb") == "a b"
    assert _cell("x" * 100).endswith("...")
    assert len(_cell("x" * 100)) == 60
