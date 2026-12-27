"""Install a LaunchAgent so expiry alerts fire when Cogdex is not open."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from cogdex.config import Settings, get_settings

LABEL = "ai.cogdex.expiry"
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _interval_seconds(settings: Settings) -> int:
    hours = max(settings.expiry_check_hours, 1.0)
    return int(hours * 3600)


# Runs notify while the interpreter exists. Once the app is gone (dragged to the
# Trash, or a DMG ejected) the agent deletes its plist and unloads itself rather
# than failing every few hours forever. $0 is the interpreter, $1 the plist.
_RUN_OR_REMOVE = (
    'if [ -x "$0" ]; then exec "$0" -m cogdex.cli notify; fi; '
    f'rm -f "$1"; exec launchctl bootout "gui/$(id -u)/{LABEL}"'
)


def is_transient_location(executable: str) -> bool:
    """True when the app runs from a place that disappears: a mounted disk image,
    or the read-only copy macOS makes for an app opened straight from Downloads."""
    return executable.startswith("/Volumes/") or "/AppTranslocation/" in executable


def render_plist(python: str, interval: int, plist: Path = PLIST_PATH) -> str:
    """launchd plist that runs ``python -m cogdex.cli notify`` on an interval."""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/sh</string>
        <string>-c</string>
        <string>{escape(_RUN_OR_REMOVE)}</string>
        <string>{escape(python)}</string>
        <string>{escape(str(plist))}</string>
    </array>
    <key>StartInterval</key>
    <integer>{interval}</integer>
    <key>RunAtLoad</key>
    <true/>
    <key>Nice</key>
    <integer>10</integer>
</dict>
</plist>
"""


def _uid() -> str:
    return str(os.getuid())


def _launchctl(action: str, plist: Path) -> None:
    domain = f"gui/{_uid()}"
    # bootout first so a rewritten plist is picked up; ignore "not loaded".
    if action == "bootstrap":
        subprocess.run(
            ["launchctl", "bootout", domain, str(plist)],
            check=False,
            capture_output=True,
        )
    subprocess.run(
        ["launchctl", action, domain, str(plist)],
        check=False,
        capture_output=True,
    )


def install_expiry_agent(
    settings: Settings | None = None, *, load: bool = True
) -> Path | None:
    """Write the LaunchAgent and ask launchd to load it. Safe to call again.

    Returns None without installing when Cogdex runs from a transient location,
    since the agent would point at an interpreter that is about to vanish.
    """
    settings = settings or get_settings()
    if is_transient_location(sys.executable):
        return None
    plist = PLIST_PATH
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_text(
        render_plist(sys.executable, _interval_seconds(settings), plist),
        encoding="utf-8",
    )
    if load and sys.platform == "darwin":
        _launchctl("bootstrap", plist)
    return plist


def uninstall_expiry_agent() -> None:
    if not PLIST_PATH.exists():
        return
    if sys.platform == "darwin":
        _launchctl("bootout", PLIST_PATH)
    PLIST_PATH.unlink(missing_ok=True)
