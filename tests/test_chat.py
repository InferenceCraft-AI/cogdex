from cogdex.db.connection import Database, init_schema, migrate_chat_threads
from cogdex.memory.chat_log import ChatLog


def test_new_chat_keeps_the_previous_thread(tmp_path) -> None:
    with Database(tmp_path / "c.db") as conn:
        log = ChatLog(conn)
        log.append("passport number", "C90215573", [], [], log.create())
        first = log.active_id()
        second = log.start_new()
        assert first != second
        log.append("visa expiry", "2028-10-14", [], [], log.active_id())

        titles = [c["title"] for c in log.summaries()]
        assert "passport number" in titles
        assert "visa expiry" in titles
        assert log.messages(first)[0]["content"] == "passport number"
        assert log.messages(second)[0]["content"] == "visa expiry"


def test_start_new_reuses_an_empty_thread(tmp_path) -> None:
    with Database(tmp_path / "c.db") as conn:
        log = ChatLog(conn)
        a = log.start_new()
        b = log.start_new()
        assert a == b


def test_legacy_messages_join_one_thread(tmp_path) -> None:
    from cogdex.db.connection import connect

    path = tmp_path / "old.db"
    conn = connect(path)
    conn.executescript(
        """
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            citations TEXT NOT NULL DEFAULT '[]',
            sources TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO chat_messages (role, content) VALUES ('user', 'old question');
        INSERT INTO chat_messages (role, content) VALUES ('assistant', 'old answer');
        """
    )
    conn.commit()
    conn.close()

    with Database(path) as migrated:
        log = ChatLog(migrated)
        assert len(log.summaries()) == 1
        assert log.messages()[0]["content"] == "old question"
        assert log.active_id() is not None


def test_migrate_is_idempotent(tmp_path) -> None:
    with Database(tmp_path / "c.db") as conn:
        log = ChatLog(conn)
        log.append("hi", "hello", [], [], log.create())
        migrate_chat_threads(conn)
        migrate_chat_threads(conn)
        assert len(ChatLog(conn).summaries()) == 1


def test_init_schema_accepts_a_fresh_file(tmp_path) -> None:
    from cogdex.db.connection import connect

    conn = connect(tmp_path / "fresh.db")
    init_schema(conn)
    assert ChatLog(conn).messages() == []
    conn.close()
