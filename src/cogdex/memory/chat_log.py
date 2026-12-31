import json
import sqlite3
from pathlib import Path

ACTIVE_KEY = "active_chat_id"
UNTITLED = "New chat"


def thread_title(text: str) -> str:
    one = " ".join(text.split())
    if not one:
        return "New chat"
    return one[:48] + ("…" if len(one) > 48 else "")


class ChatLog:
    """Saved chat threads. New chat starts another thread; older ones stay listed."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def active_id(self) -> int | None:
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key = ?", (ACTIVE_KEY,)
        ).fetchone()
        if row:
            try:
                chat_id = int(row["value"])
            except ValueError:
                chat_id = 0
            if chat_id and self.conn.execute(
                "SELECT 1 FROM chats WHERE id = ?", (chat_id,)
            ).fetchone():
                return chat_id
        latest = self.conn.execute(
            "SELECT id FROM chats ORDER BY updated_at DESC, id DESC LIMIT 1"
        ).fetchone()
        return int(latest["id"]) if latest else None

    def set_active(self, chat_id: int) -> None:
        if not self.conn.execute("SELECT 1 FROM chats WHERE id = ?", (chat_id,)).fetchone():
            raise KeyError(chat_id)
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (ACTIVE_KEY, str(chat_id)),
        )

    def create(self, title: str = UNTITLED) -> int:
        chat_id = self.conn.execute(
            "INSERT INTO chats (title) VALUES (?)", (title,)
        ).lastrowid
        if chat_id is None:
            raise RuntimeError("could not create chat")
        self.set_active(chat_id)
        return chat_id

    def start_new(self) -> int:
        """Open a blank thread. Reuse the current one if nothing was asked in it yet."""
        current = self.active_id()
        if current is not None and not self.messages(current) and self._untitled(current):
            return current
        return self.create()

    def _untitled(self, chat_id: int) -> bool:
        row = self.conn.execute("SELECT title FROM chats WHERE id = ?", (chat_id,)).fetchone()
        return bool(row) and row["title"] in (UNTITLED, "")

    def begin(self, question: str) -> int:
        """The thread a question belongs to, settled before it is answered.

        Naming it now also stops "New chat" from reusing it as a blank one while the
        first answer is still being written.
        """
        chat_id = self.active_id() or self.create()
        self._touch(chat_id, question)
        return chat_id

    def abandon(self, chat_id: int) -> None:
        """The answer failed. A thread with nothing else in it is blank again."""
        if not self.messages(chat_id):
            self.conn.execute("UPDATE chats SET title = ? WHERE id = ?", (UNTITLED, chat_id))

    def activate(self, chat_id: int) -> None:
        self.set_active(chat_id)

    def delete_chat(self, chat_id: int) -> int:
        was_active = self.active_id() == chat_id
        deleted = self.conn.execute(
            "DELETE FROM chat_messages WHERE chat_id = ?", (chat_id,)
        ).rowcount
        self.conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
        if was_active:
            latest = self.conn.execute(
                "SELECT id FROM chats ORDER BY updated_at DESC, id DESC LIMIT 1"
            ).fetchone()
            if latest:
                self.set_active(int(latest["id"]))
            else:
                self.conn.execute("DELETE FROM settings WHERE key = ?", (ACTIVE_KEY,))
        return deleted

    def summaries(self) -> list[dict]:
        active = self.active_id()
        rows = self.conn.execute(
            """
            SELECT c.id, c.title, c.updated_at,
                   (SELECT content FROM chat_messages
                    WHERE chat_id = c.id AND role = 'user' ORDER BY id LIMIT 1) AS preview
            FROM chats c
            ORDER BY c.updated_at DESC, c.id DESC
            """
        ).fetchall()
        chats: list[dict] = []
        for row in rows:
            preview = row["preview"]
            if preview is None and row["id"] != active:
                continue
            chats.append(
                {
                    "id": row["id"],
                    "title": row["title"],
                    "updated_at": row["updated_at"],
                    "preview": preview or "",
                    "active": row["id"] == active,
                }
            )
        return chats

    def _touch(self, chat_id: int, question: str) -> None:
        """Name a new thread after its first question, and move it up the list."""
        if self._untitled(chat_id):
            self.conn.execute(
                "UPDATE chats SET title = ?, updated_at = datetime('now') WHERE id = ?",
                (thread_title(question), chat_id),
            )
        else:
            self.conn.execute(
                "UPDATE chats SET updated_at = datetime('now') WHERE id = ?",
                (chat_id,),
            )

    def append(
        self,
        question: str,
        answer: str,
        citations: list[str],
        sources: list[dict],
        chat_id: int,
    ) -> bool:
        """Save an exchange in the thread it was asked in, open or not.

        False, saving nothing, if that thread was deleted while the answer was written.
        """
        if not self.conn.execute("SELECT 1 FROM chats WHERE id = ?", (chat_id,)).fetchone():
            return False
        # Keep only the chunks behind a citation: the rest were retrieved but unused,
        # and each one is another copy of document text sitting in the chat log.
        cited = set(citations)
        kept = [
            {
                "content": source["content"],
                "source_path": source.get("source_path"),
                "chunk_index": source.get("chunk_index"),
            }
            for source in sources
            if source.get("source_path") and Path(source["source_path"]).name in cited
        ]
        self._touch(chat_id, question)
        self.conn.execute(
            "INSERT INTO chat_messages (chat_id, role, content) VALUES (?, 'user', ?)",
            (chat_id, question),
        )
        self.conn.execute(
            "INSERT INTO chat_messages (chat_id, role, content, citations, sources) "
            "VALUES (?, 'assistant', ?, ?, ?)",
            (chat_id, answer, json.dumps(citations), json.dumps(kept)),
        )
        return True

    def messages(self, chat_id: int | None = None) -> list[dict]:
        target = chat_id if chat_id is not None else self.active_id()
        if target is None:
            return []
        rows = self.conn.execute(
            "SELECT role, content, citations, sources FROM chat_messages "
            "WHERE chat_id = ? ORDER BY id",
            (target,),
        ).fetchall()
        return [
            {
                "role": row["role"],
                "content": row["content"],
                "citations": json.loads(row["citations"]),
                "sources": json.loads(row["sources"]),
            }
            for row in rows
        ]

    def clear(self) -> int:
        """Clear the active thread's messages (legacy New chat / DELETE /chat)."""
        chat_id = self.active_id()
        if chat_id is None:
            return self.conn.execute("DELETE FROM chat_messages").rowcount
        return self.conn.execute(
            "DELETE FROM chat_messages WHERE chat_id = ?", (chat_id,)
        ).rowcount
