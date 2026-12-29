"""Pending field confirmations. Confirmed rows become episodic facts."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from cogdex.extract import KIND_LABELS, ExtractedField, Extraction, extract
from cogdex.insurance import KIND_LABELS as INSURANCE_KINDS
from cogdex.memory.episodic import DOC_SOURCE, EpisodicMemory, Fact


@dataclass(frozen=True)
class Review:
    id: int
    path: str
    kind: str
    subject: str
    status: str
    fields: list[ExtractedField]
    created_at: str

    @property
    def name(self) -> str:
        return Path(self.path).name


def _row(row: sqlite3.Row) -> Review:
    raw = json.loads(row["fields"])
    fields = [ExtractedField(item["predicate"], item["object"]) for item in raw]
    return Review(
        id=row["id"],
        path=row["path"],
        kind=row["kind"],
        subject=row["subject"],
        status=row["status"],
        fields=fields,
        created_at=row["created_at"],
    )


def _fields_json(fields: list[ExtractedField] | tuple[ExtractedField, ...]) -> str:
    return json.dumps([{"predicate": f.predicate, "object": f.object} for f in fields])


def upsert_from_text(conn: sqlite3.Connection, path: str, text: str) -> Review | None:
    """Create or refresh a pending review when the file has confirmable fields.

    A dismissed or confirmed review is left alone unless the extracted fields
    changed — a re-scan of the same card should not nag, a renewed passport should.
    """
    found = extract(path, text)
    if found is None:
        return None
    return upsert(conn, found)


def upsert(conn: sqlite3.Connection, found: Extraction) -> Review | None:
    payload = _fields_json(found.fields)
    existing = conn.execute(
        "SELECT id, status, fields FROM reviews WHERE path = ?", (found.path,)
    ).fetchone()
    if existing:
        if existing["fields"] == payload and existing["status"] != "pending":
            return None
        conn.execute(
            """
            UPDATE reviews
            SET kind = ?, subject = ?, status = 'pending', fields = ?,
                created_at = datetime('now'), resolved_at = NULL
            WHERE id = ?
            """,
            (found.kind, found.subject, payload, existing["id"]),
        )
        review_id = existing["id"]
    else:
        cursor = conn.execute(
            """
            INSERT INTO reviews (path, kind, subject, status, fields)
            VALUES (?, ?, ?, 'pending', ?)
            """,
            (found.path, found.kind, found.subject, payload),
        )
        review_id = cursor.lastrowid or 0
    return get(conn, review_id)


def get(conn: sqlite3.Connection, review_id: int) -> Review | None:
    row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
    return _row(row) if row else None


def list_reviews(conn: sqlite3.Connection, status: str | None = "pending") -> list[Review]:
    if status:
        rows = conn.execute(
            "SELECT * FROM reviews WHERE status = ? ORDER BY created_at DESC",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM reviews ORDER BY created_at DESC").fetchall()
    return [_row(row) for row in rows]


def _resolved(path: Path) -> Path:
    return path.expanduser().resolve()


def pending_under(conn: sqlite3.Connection, root: Path) -> list[Review]:
    """Pending reviews for ``root`` itself, or every file under it."""
    root = _resolved(root)
    pending = list_reviews(conn, status="pending")
    matched: list[Review] = []
    for item in pending:
        location = _resolved(Path(item.path))
        if location == root or root in location.parents:
            matched.append(item)
    return matched


# Raise this when ``extract`` learns to read more, so documents read by an older
# version are looked at again.
DETAILS_VERSION = "3"
_DETAILS_KEY = "details_version"


def _offer_new_details(conn: sqlite3.Connection, documents: dict[str, str]) -> list[Review]:
    """After an update, offer what this version finds and the last one did not.

    Once per version, so a detail left out on purpose is not asked about forever.
    What was already confirmed keeps the value it was confirmed with.
    """
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (_DETAILS_KEY,)).fetchone()
    if row and row[0] == DETAILS_VERSION:
        return []
    offered: list[Review] = []
    for item in list_reviews(conn, status=None):
        text = documents.get(item.path)
        if text is None:
            continue
        found = extract(item.path, text)
        if found is None:
            continue
        if item.status != "pending":
            # Turned down or saved, it comes back only with something new to check.
            had = {f.predicate: f.object for f in item.fields}
            if all(f.predicate in had for f in found.fields):
                continue
            kept = tuple(
                ExtractedField(f.predicate, had.get(f.predicate, f.object)) for f in found.fields
            )
            found = Extraction(found.path, found.kind, found.subject or item.subject, kept)
        review = upsert(conn, found)
        if review:
            offered.append(review)
    conn.execute(
        "INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (_DETAILS_KEY, DETAILS_VERSION)
    )
    return offered


def backfill(conn: sqlite3.Connection, documents: dict[str, str]) -> list[Review]:
    """Queue reviews for indexed documents that have never been confirmed."""
    known = {row["path"] for row in conn.execute("SELECT path FROM reviews")}
    created: list[Review] = _offer_new_details(conn, documents)
    for path, text in documents.items():
        if path in known:
            continue
        review = upsert_from_text(conn, path, text)
        if review:
            created.append(review)
    return created


_INSURANCE_KIND = "insurance kind"
_POLICY_DETAILS = {"member id", "group number", "policy number", "policy ends"}


def _named_for_policy(kind: str, fields: list[ExtractedField]) -> list[ExtractedField]:
    """"policy number" → "car insurance policy number": say which document it is from.

    A person has several policies. Saved under the bare label, the car policy's
    number would replace the home policy's, or sit beside the wrong kind.
    """
    if kind in ("passport", "visa", "licence", "approval"):
        # Likewise a visa's expiry must not replace, or pass for, the passport's.
        return [
            ExtractedField(f"{KIND_LABELS[kind].lower()} {f.predicate.strip()}", f.object)
            if f.predicate.strip() in ("date of expiry", "date of issue", "start date")
            else f
            for f in fields
        ]
    if kind != "renters" and kind not in INSURANCE_KINDS:
        return fields
    typed = (f.object.strip() for f in fields if f.predicate.strip() == _INSURANCE_KIND)
    policy = (next(typed, "") or KIND_LABELS[kind]).lower()
    return [
        ExtractedField(f"{policy} {f.predicate.strip()}", f.object)
        if f.predicate.strip() in _POLICY_DETAILS
        else f
        for f in fields
        if f.predicate.strip() != _INSURANCE_KIND
    ]


def confirm(
    conn: sqlite3.Connection,
    review_id: int,
    subject: str,
    fields: list[ExtractedField],
) -> list[dict]:
    """Write the chosen fields as facts. Unselected or empty values are skipped."""
    review = get(conn, review_id)
    if review is None:
        raise KeyError(review_id)
    if review.status != "pending":
        raise ValueError(f"Review {review_id} is already {review.status}")

    about = subject.strip()
    if not about:
        raise ValueError("A name is required to save these values")

    memory = EpisodicMemory(conn)
    saved: list[dict] = []
    for field in _named_for_policy(review.kind, fields):
        predicate = field.predicate.strip()
        value = field.object.strip()
        if not predicate or not value:
            continue
        fact_id = memory.remember_replacing(
            Fact(
                subject=about,
                predicate=predicate,
                object=value,
                # The document, not the review: reviews are dropped on Rebuild,
                # and deleting the file must still find these to forget them.
                source_msg_id=f"{DOC_SOURCE}{review.path}",
            )
        )
        saved.append(
            {"id": fact_id, "subject": about, "predicate": predicate, "object": value}
        )
    if saved:
        # Saved again as "Maya Elena Rivera", it must not leave a second "Maya".
        labels = {item["predicate"] for item in saved}
        if "full name" in labels:
            labels.add("given names")
        memory.forget_other_names(review.path, about, labels)

    conn.execute(
        """
        UPDATE reviews
        SET subject = ?, status = 'confirmed', fields = ?, resolved_at = datetime('now')
        WHERE id = ?
        """,
        (about, _fields_json(fields), review_id),
    )
    return saved


def dismiss(conn: sqlite3.Connection, review_id: int) -> bool:
    review = get(conn, review_id)
    if review is None:
        return False
    conn.execute(
        "UPDATE reviews SET status = 'dismissed', resolved_at = datetime('now') WHERE id = ?",
        (review_id,),
    )
    return True


def clear(conn: sqlite3.Connection) -> int:
    return conn.execute("DELETE FROM reviews").rowcount
