"""How far the one-time setup download has got, for the setup screen to poll."""

from __future__ import annotations

import threading
import time

_lock = threading.Lock()
_current: dict | None = None


def report(step: str, received: int, total: int) -> None:
    """Record bytes so far. ``total`` is 0 when the size is not known."""
    global _current
    now = time.monotonic()
    with _lock:
        moved = _current is None or (step, received) != (_current["step"], _current["received"])
        _current = {
            "step": step,
            "received": received,
            "total": total,
            "moved_at": now if moved else _current["moved_at"],
        }


def clear() -> None:
    global _current
    with _lock:
        _current = None


def snapshot() -> dict | None:
    """Current download, with ``idle_seconds`` since the last new byte."""
    with _lock:
        if _current is None:
            return None
        return {
            "step": _current["step"],
            "received": _current["received"],
            "total": _current["total"],
            "idle_seconds": int(time.monotonic() - _current["moved_at"]),
        }
