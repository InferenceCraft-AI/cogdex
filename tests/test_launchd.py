import os
import plistlib
import subprocess
from pathlib import Path

import pytest

from cogdex.notify import launchd
from cogdex.notify.launchd import LABEL, is_transient_location, render_plist


def test_plist_runs_notify_on_an_interval() -> None:
    xml = render_plist("/opt/cogdex/python", 21600)
    assert f"<string>{LABEL}</string>" in xml
    assert "<string>/opt/cogdex/python</string>" in xml
    assert "notify" in xml
    assert "<integer>21600</integer>" in xml
    assert "<key>RunAtLoad</key>" in xml


def _program(python: str, plist: Path) -> list[str]:
    return plistlib.loads(render_plist(python, 3600, plist).encode())["ProgramArguments"]


def _fake_launchctl(tmp_path: Path) -> tuple[dict[str, str], Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "launchctl-calls"
    fake = bin_dir / "launchctl"
    fake.write_text(f'#!/bin/sh\necho "$@" >> "{calls}"\n')
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:/usr/bin:/bin"}
    return env, calls


def test_agent_runs_notify_while_the_app_exists(tmp_path: Path) -> None:
    python = tmp_path / "python3"
    out = tmp_path / "ran"
    python.write_text(f'#!/bin/sh\necho "$@" > "{out}"\n')
    python.chmod(0o755)
    plist = tmp_path / "agent.plist"
    plist.write_text("x")
    env, calls = _fake_launchctl(tmp_path)

    subprocess.run(_program(str(python), plist), env=env, check=True)

    assert out.read_text().split() == ["-m", "cogdex.cli", "notify"]
    assert plist.exists()
    assert not calls.exists()


def test_agent_removes_itself_once_the_app_is_gone(tmp_path: Path) -> None:
    plist = tmp_path / "agent.plist"
    plist.write_text("x")
    env, calls = _fake_launchctl(tmp_path)

    subprocess.run(_program(str(tmp_path / "Trash/Cogdex.app/python3"), plist), env=env, check=True)

    assert not plist.exists()
    assert calls.read_text().strip() == f"bootout gui/{os.getuid()}/{LABEL}"


@pytest.mark.parametrize(
    ("path", "transient"),
    [
        ("/Volumes/Cogdex/Cogdex.app/Contents/Resources/python/bin/python3", True),
        ("/private/var/folders/x/T/AppTranslocation/ABC/d/Cogdex.app/python3", True),
        ("/Applications/Cogdex.app/Contents/Resources/python/bin/python3", False),
        ("/Users/sam/Applications/Cogdex.app/Contents/Resources/python/bin/python3", False),
    ],
)
def test_transient_locations(path: str, transient: bool) -> None:
    assert is_transient_location(path) is transient


def test_install_skips_transient_location(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launchd, "PLIST_PATH", tmp_path / "agent.plist")
    monkeypatch.setattr(launchd.sys, "executable", "/Volumes/Cogdex/Cogdex.app/python3")
    assert launchd.install_expiry_agent(load=False) is None
    assert not (tmp_path / "agent.plist").exists()
