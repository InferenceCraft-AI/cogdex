"""Log files a user can send when something goes wrong."""

from __future__ import annotations

from pathlib import Path
from typing import IO

from cogdex.config import Settings

MAX_LOG_BYTES = 5 * 1024 * 1024


def open_log(settings: Settings, name: str) -> IO[bytes]:
    """Open ``<log_dir>/<name>.log`` for appending, keeping one older copy."""
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    path = settings.log_dir / f"{name}.log"
    _rotate(path)
    return path.open("ab")


def _rotate(path: Path) -> None:
    try:
        if path.stat().st_size > MAX_LOG_BYTES:
            path.replace(path.with_suffix(".1.log"))
    except FileNotFoundError:
        pass
