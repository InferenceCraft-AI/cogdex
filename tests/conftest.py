from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolated_logs(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    log_dir = tmp_path_factory.mktemp("logs")
    monkeypatch.setenv("COGDEX_LOG_DIR", str(log_dir))
    return log_dir


@pytest.fixture(autouse=True)
def _leave_the_real_model_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests with a fake chat must not reload the model in the running Ollama."""
    monkeypatch.setenv("COGDEX_CHAT_CACHE_LIMIT_GB", "0")


@pytest.fixture(autouse=True)
def _leave_the_real_reminders_alone(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deleting everything uninstalls the LaunchAgent; never the developer's own."""
    from cogdex.notify import launchd

    monkeypatch.setattr(launchd, "PLIST_PATH", tmp_path_factory.mktemp("agent") / "agent.plist")


@pytest.fixture(autouse=True)
def _same_dates_on_every_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    """The region of the Mac running the tests must not change what they read."""
    from cogdex import dates

    monkeypatch.setattr(dates, "_region", lambda: None)
