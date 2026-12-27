from pathlib import Path

from cogdex import logs
from cogdex.config import Settings


def test_open_log_appends(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, log_dir=tmp_path / "logs")
    with logs.open_log(settings, "backend") as f:
        f.write(b"one\n")
    with logs.open_log(settings, "backend") as f:
        f.write(b"two\n")
    assert (tmp_path / "logs" / "backend.log").read_text() == "one\ntwo\n"


def test_open_log_keeps_one_older_copy(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(logs, "MAX_LOG_BYTES", 10)
    settings = Settings(data_dir=tmp_path, log_dir=tmp_path / "logs")
    with logs.open_log(settings, "engine") as f:
        f.write(b"x" * 20)
    with logs.open_log(settings, "engine") as f:
        f.write(b"fresh\n")
    assert (tmp_path / "logs" / "engine.1.log").read_text() == "x" * 20
    assert (tmp_path / "logs" / "engine.log").read_text() == "fresh\n"
