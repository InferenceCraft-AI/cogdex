import sqlite3
from dataclasses import dataclass

# source_msg_id prefix for facts saved from a document's review ("doc:/path/to.pdf").
# Facts typed in by hand have no source and are never removed with a document.
DOC_SOURCE = "doc:"


@dataclass
class Fact:
    subject: str
    predicate: str
    object: str
    confidence: float = 1.0
    source_msg_id: str | None = None


class EpisodicMemory:
    """Structured fact storage extracted via LLM tool calls."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def remember(self, fact: Fact) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO facts (subject, predicate, object, confidence, source_msg_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (fact.subject, fact.predicate, fact.object, fact.confidence, fact.source_msg_id),
        )
        return cursor.lastrowid or 0

    def remember_replacing(self, fact: Fact) -> int:
        """Store ``fact``, replacing any earlier value for the same subject and label."""
        for row in self.recall(subject=fact.subject, predicate=fact.predicate):
            self.forget(row["id"])
        return self.remember(fact)

    def recall(self, subject: str | None = None, predicate: str | None = None) -> list[dict]:
        clauses: list[str] = []
        params: list[str] = []

        if subject:
            clauses.append("subject = ?")
            params.append(subject)
        if predicate:
            clauses.append("predicate = ?")
            params.append(predicate)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"""
            SELECT id, subject, predicate, object, confidence, created_at
            FROM facts
            {where}
            ORDER BY created_at DESC, id DESC
            """,
            params,
        ).fetchall()
        return [dict(row) for row in rows]

    def saved_from_documents(self) -> dict[tuple[str, str], str]:
        """(path, detail) → the value confirmed for it, newest first."""
        saved: dict[tuple[str, str], str] = {}
        for source, predicate, value in self.conn.execute(
            "SELECT source_msg_id, predicate, object FROM facts WHERE source_msg_id LIKE ? ORDER BY id DESC",
            (f"{DOC_SOURCE}%",),
        ):
            saved.setdefault((source.removeprefix(DOC_SOURCE), predicate), value)
        return saved

    def forget(self, fact_id: int) -> bool:
        cursor = self.conn.execute("DELETE FROM facts WHERE id = ?", (fact_id,))
        return cursor.rowcount > 0

    def _sources(self, path: str) -> list[str]:
        """Every source_msg_id that means "saved from this document"."""
        # Older facts point at the review id instead of the document.
        legacy = self.conn.execute("SELECT id FROM reviews WHERE path = ?", (path,))
        return [f"{DOC_SOURCE}{path}", *(f"review:{row[0]}" for row in legacy)]

    def move_document(self, old: str, new: str) -> None:
        """Link facts saved from ``old`` to ``new``, after a rename or move."""
        for source in self._sources(old):
            self.conn.execute(
                "UPDATE facts SET source_msg_id = ? WHERE source_msg_id = ?",
                (f"{DOC_SOURCE}{new}", source),
            )

    def forget_from_documents(self, paths: list[str]) -> int:
        """Delete facts that were saved from these documents' reviews."""
        removed = 0
        for path in paths:
            for source in self._sources(path):
                removed += self.conn.execute(
                    "DELETE FROM facts WHERE source_msg_id = ?", (source,)
                ).rowcount
        return removed

    def forget_other_names(self, path: str, subject: str, predicates: set[str]) -> int:
        """Drop these details of the document at ``path`` saved under any other name."""
        dropped = 0
        for source in self._sources(path):
            rows = self.conn.execute(
                "SELECT id, subject, predicate FROM facts WHERE source_msg_id = ?", (source,)
            ).fetchall()
            for row in rows:
                if row["subject"] != subject and row["predicate"] in predicates:
                    dropped += self.forget(row["id"])
        return dropped

    def clear(self) -> int:
        cursor = self.conn.execute("DELETE FROM facts")
        return cursor.rowcount

    def format_for_prompt(self, facts: list[dict]) -> str:
        if not facts:
            return ""
        lines = [f"- {f['subject']} {f['predicate']} {f['object']}" for f in facts]
        return "Known facts:\n" + "\n".join(lines)
