import sqlite3
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from cogdex.expiry import Expiry

# Days before expiry at which to notify; 0 is the day it expires.
MILESTONES = (180, 90, 30, 7, 0)

# An expiry older than this is history (an old passport), not news.
STALE_AFTER_DAYS = 30


def schedule_reminder(
    conn: sqlite3.Connection,
    title: str,
    due_at: datetime,
    body: str | None = None,
    tz: str = "UTC",
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO reminders (title, body, due_at, timezone)
        VALUES (?, ?, ?, ?)
        """,
        (title, body, due_at.isoformat(), tz),
    )
    return cursor.lastrowid or 0


def fire_due_reminders(conn: sqlite3.Connection) -> list[dict]:
    now = datetime.now(UTC).isoformat()
    rows = conn.execute(
        """
        SELECT id, title, body FROM reminders
        WHERE status = 'pending' AND due_at <= ?
        ORDER BY due_at ASC
        """,
        (now,),
    ).fetchall()

    fired: list[dict] = []
    for row in rows:
        send_macos_notification(row["title"], row["body"] or "")
        conn.execute("UPDATE reminders SET status = 'fired' WHERE id = ?", (row["id"],))
        fired.append(dict(row))
    return fired


def expiry_message(expiry: Expiry, today: date) -> tuple[str, str]:
    days = expiry.days_left(today)
    when = f"{expiry.expires_on:%-d %B %Y}"
    if days < 0:
        return f"{expiry.name} has expired", f"It expired on {when}."
    if days == 0:
        return f"{expiry.name} expires today", f"Expiry date: {when}."
    if days <= 31:
        span = "tomorrow" if days == 1 else f"in {days} days"
    else:
        span = f"in about {round(days / 30.4)} months"
    title = f"{expiry.name} expires {span}"
    if expiry.kind == "Passport":
        return title, (
            f"Expiry date: {when}. Many countries require six months of validity to travel."
        )
    return title, f"Expiry date: {when}. Plan the renewal now."


def claim_due_notices(
    conn: sqlite3.Connection,
    expiries: list[Expiry],
    today: date,
) -> list[dict[str, str | int]]:
    """Mark due milestones as sent and return their title/body for the app to show.

    Recording first means a crash after the banner still will not nag again.
    Only the most urgent milestone reached is returned, so a first run on a visa
    expiring next week does not also announce the 6-month and 3-month warnings.
    """
    claimed: list[dict[str, str | int]] = []
    for expiry in expiries:
        days = expiry.days_left(today)
        if days < -STALE_AFTER_DAYS:
            continue
        reached = [m for m in MILESTONES if days <= m]
        if not reached:
            continue
        milestone = min(reached)
        already = conn.execute(
            "SELECT 1 FROM expiry_notices WHERE path = ? AND expires_on = ? AND milestone = ?",
            (expiry.path, expiry.expires_on.isoformat(), milestone),
        ).fetchone()
        if already:
            continue
        title, body = expiry_message(expiry, today)
        conn.executemany(
            "INSERT OR IGNORE INTO expiry_notices (path, expires_on, milestone) VALUES (?, ?, ?)",
            [(expiry.path, expiry.expires_on.isoformat(), m) for m in reached],
        )
        claimed.append(
            {
                "path": expiry.path,
                "milestone": milestone,
                "title": title,
                "body": body,
            }
        )
    return claimed


def notify_expiries(
    conn: sqlite3.Connection,
    expiries: list[Expiry],
    today: date,
    send=None,
) -> list[tuple[str, int]]:
    """Claim due notices and deliver them through ``send`` (osascript by default)."""
    send = send or send_macos_notification
    sent: list[tuple[str, int]] = []
    for notice in claim_due_notices(conn, expiries, today):
        send(str(notice["title"]), str(notice["body"]))
        sent.append((str(notice["path"]), int(notice["milestone"])))
    return sent


def _applescript_string(value: str) -> str:
    """Quote for a single AppleScript string literal."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _banner_text(value: str) -> str:
    # Notification Center strips ASCII spaces from osascript banners on macOS 14+.
    # A non-breaking space is drawn the same and survives.
    return value.replace(" ", "\u00a0")


def notification_script(title: str, body: str) -> str:
    # Fallback only — System Events avoids a blank Script Editor window, but
    # the banner still shows Script Editor's icon. Prefer Cogdex.app via
    # ``cogdex_notify_binary``.
    return (
        'tell application "System Events"\n'
        f"display notification {_applescript_string(_banner_text(body))} "
        f"with title {_applescript_string(_banner_text(title))}\n"
        "end tell"
    )


def cogdex_notify_binary() -> Path | None:
    """Path to Cogdex.app's MacOS binary, which posts notices with our icon."""
    exe = Path(sys.executable).resolve()
    for parent in exe.parents:
        candidate = parent / "MacOS" / "Cogdex"
        if candidate.is_file():
            return candidate
    for candidate in (
        Path("/Applications/Cogdex.app/Contents/MacOS/Cogdex"),
        Path.home() / "Applications" / "Cogdex.app" / "Contents" / "MacOS" / "Cogdex",
    ):
        if candidate.is_file():
            return candidate
    return None


def send_macos_notification(title: str, body: str) -> None:
    binary = cogdex_notify_binary()
    if binary is not None:
        # ``Cogdex --notify`` uses User Notifications as com.cogdex.app.
        result = subprocess.run(
            [str(binary), "--notify", title, body],
            check=False,
            capture_output=True,
        )
        if result.returncode == 0:
            return
    subprocess.run(
        ["osascript", "-e", notification_script(title, body)],
        check=False,
        capture_output=True,
    )
