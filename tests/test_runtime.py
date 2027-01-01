import hashlib
import io
import os
import socket
import subprocess
import sys
import tarfile
import threading
from pathlib import Path

import httpx
import pytest

from cogdex.config import Settings
from cogdex.inference import runtime
from cogdex.inference.ollama import OllamaError
from cogdex.inference.runtime import (
    friendly_engine_error,
    install_engine,
    start_engine,
    status_message,
    stop_engine,
)


def test_friendly_error_never_names_ollama(monkeypatch) -> None:
    monkeypatch.setattr("cogdex.inference.runtime.engine_installed", lambda *_a, **_k: True)
    text = friendly_engine_error(OllamaError("Cannot reach Ollama at http://127.0.0.1:11434"))
    assert "Ollama" not in text
    assert "ollama" not in text
    assert "Ready" in text or "ready" in text.lower() or "Setup" in text


def test_friendly_error_when_engine_missing(monkeypatch) -> None:
    monkeypatch.setattr("cogdex.inference.runtime.engine_installed", lambda *_a, **_k: False)
    text = friendly_engine_error(OllamaError("Cannot reach Ollama"))
    assert "Ollama" not in text
    assert "download" in text.lower()


def test_friendly_error_for_missing_models() -> None:
    text = friendly_engine_error(OllamaError("Pull it with `ollama pull llama3.2`."))
    assert "Ollama" not in text
    assert "ollama" not in text
    assert "download" in text.lower()


def test_status_message_when_ready() -> None:
    assert "Ready" in status_message(installed=True, reachable=True, models_ready=True)


@pytest.mark.parametrize(
    ("installed", "reachable", "models_ready"),
    [(False, False, False), (True, False, False), (True, True, False)],
)
def test_status_message_never_names_the_engine(installed, reachable, models_ready) -> None:
    text = status_message(
        installed=installed, reachable=reachable, models_ready=models_ready
    )
    assert "Ollama" not in text
    assert "ollama" not in text
    assert "sqlite" not in text.lower()


def _ollama_tarball() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        payload = b"#!/bin/sh\nexit 0\n"
        info = tarfile.TarInfo(name="bin/ollama")
        info.size = len(payload)
        info.mode = 0o755
        tar.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


class _FakeStream:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def __enter__(self) -> "_FakeStream":
        return self

    def __exit__(self, *_args) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    def iter_bytes(self, _size: int = 0):
        yield self._data


class _FakeClient:
    def __init__(self, data: bytes, **_kwargs) -> None:
        self._data = data

    def __enter__(self) -> "_FakeClient":
        return self

    def __exit__(self, *_args) -> None:
        return None

    def stream(self, _method: str, _url: str) -> _FakeStream:
        return _FakeStream(self._data)


def test_install_engine_extracts_binary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = _ollama_tarball()
    monkeypatch.setattr(
        "cogdex.inference.runtime.httpx.Client",
        lambda **kwargs: _FakeClient(archive, **kwargs),
    )
    monkeypatch.setattr(runtime, "ENGINE_ARCHIVE_SHA256", hashlib.sha256(archive).hexdigest())
    settings = Settings(data_dir=tmp_path)
    binary = install_engine(settings)
    assert binary.name == "ollama"
    assert binary.is_file()
    assert binary.parent == tmp_path / "engine" / "bin"


def test_install_engine_rejects_tampered_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = _ollama_tarball()
    monkeypatch.setattr(
        "cogdex.inference.runtime.httpx.Client",
        lambda **kwargs: _FakeClient(archive, **kwargs),
    )
    monkeypatch.setattr(runtime, "ENGINE_ARCHIVE_SHA256", "0" * 64)
    settings = Settings(data_dir=tmp_path)
    with pytest.raises(OllamaError, match="internet"):
        install_engine(settings)
    assert runtime.find_engine_binary(tmp_path / "engine") is None
    assert not (tmp_path / "engine" / "engine.tgz").exists()


def test_engine_download_is_pinned() -> None:
    assert "/latest/" not in runtime.ENGINE_ARCHIVE_URL
    assert runtime.ENGINE_VERSION in runtime.ENGINE_ARCHIVE_URL
    assert len(runtime.ENGINE_ARCHIVE_SHA256) == 64


def test_install_engine_skips_download_when_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "engine"
    dest.mkdir()
    existing = dest / "ollama"
    existing.write_text("#!/bin/sh\n")
    existing.chmod(0o755)

    def boom(**_kwargs):
        raise AssertionError("should not download")

    monkeypatch.setattr("cogdex.inference.runtime.httpx.Client", boom)
    settings = Settings(data_dir=tmp_path)
    assert install_engine(settings) == existing


def test_install_engine_explains_offline_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FailClient:
        def __init__(self, **_kwargs) -> None:
            pass

        def __enter__(self) -> "FailClient":
            return self

        def __exit__(self, *_args) -> None:
            return None

        def stream(self, _method: str, _url: str):
            raise httpx.ConnectError("refused")

    monkeypatch.setattr("cogdex.inference.runtime.httpx.Client", FailClient)
    settings = Settings(data_dir=tmp_path)
    with pytest.raises(OllamaError, match="internet"):
        install_engine(settings)


@pytest.fixture(autouse=True)
def _no_owned_engine() -> None:
    runtime._started_engine = None
    yield
    stop_engine()


def test_stop_engine_terminates_process_we_started() -> None:
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=True,
    )
    runtime._started_engine = proc
    stop_engine()
    assert proc.poll() is not None
    assert runtime._started_engine is None


def test_stop_engine_is_a_noop_when_we_did_not_start() -> None:
    stop_engine()
    assert runtime._started_engine is None


def test_start_engine_skips_when_already_reachable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime, "engine_reachable", lambda *_a, **_k: True)

    def boom(*_a, **_k):
        raise AssertionError("should not launch")

    monkeypatch.setattr(subprocess, "Popen", boom)
    start_engine(Settings(data_dir=tmp_path))
    assert runtime._started_engine is None


def test_start_engine_remembers_the_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dummy = tmp_path / "ollama"
    dummy.write_text("#!/bin/sh\n")
    dummy.chmod(0o755)
    monkeypatch.setattr(runtime, "engine_reachable", lambda *_a, **_k: False)
    monkeypatch.setattr(runtime, "engine_binary", lambda *_a, **_k: dummy)

    launched: list[list[str]] = []
    real_popen = subprocess.Popen

    def fake_popen(args, **_kwargs):
        launched.append(list(args))
        return real_popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            start_new_session=True,
        )

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    start_engine(Settings(data_dir=tmp_path))
    assert launched == [[str(dummy), "serve"]]
    assert runtime._started_engine is not None
    pid = runtime._started_engine.pid
    stop_engine()
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_setup_errors_say_what_went_wrong() -> None:
    from cogdex.inference.runtime import friendly_engine_error

    def shown(message: str, downloading: bool = True) -> str:
        return friendly_engine_error(OllamaError(message), downloading=downloading)

    old = "Ollama error (500): pull model manifest: 412: requires a newer version of Ollama."
    assert "too old" in shown(old)
    assert "out of space" in shown("Ollama error (500): write blobs: no space left on device")
    assert "internet" in shown("Ollama error (500): dial tcp: lookup registry: no such host")
    assert "internet" in shown("Ollama request failed: The read operation timed out")
    # Answering a question never uses the internet, so it must not be blamed.
    assert "internet" not in shown("Ollama request failed: The read operation timed out", False)


def test_model_download_progress_is_visible_then_cleared(monkeypatch: pytest.MonkeyPatch) -> None:
    from cogdex.inference import progress, runtime

    seen = []

    class Client:
        def __init__(self, _settings) -> None:
            pass

        def list_models(self) -> list[str]:
            return []

        def model_present(self, _name, _available) -> bool:
            return False

        def pull(self, _name, on_progress=None) -> None:
            on_progress(40, 100)
            seen.append(progress.snapshot())

    monkeypatch.setattr(runtime, "OllamaClient", Client)
    runtime.ensure_models(Settings())
    assert [(s["step"], s["received"], s["total"]) for s in seen] == [
        ("chat", 40, 100),
        ("embedding", 40, 100),
    ]
    assert progress.snapshot() is None


def test_the_mac_app_never_uses_an_ollama_the_user_installed(tmp_path: Path, monkeypatch) -> None:
    theirs = tmp_path / "bin" / "ollama"
    theirs.parent.mkdir()
    theirs.write_text("#!/bin/sh\n")
    theirs.chmod(0o755)
    monkeypatch.setattr(runtime.shutil, "which", lambda _name: str(theirs))
    shared = Settings(data_dir=tmp_path / "data")
    own = Settings(data_dir=tmp_path / "data", own_engine=True)
    assert runtime.engine_binary(shared) == theirs
    # So setup downloads Cogdex's own.
    assert runtime.engine_binary(own) is None
    assert runtime.engine_app(own) is None
    assert not runtime.engine_installed(own)

    mine = tmp_path / "data" / "engine" / "ollama"
    mine.parent.mkdir(parents=True)
    mine.write_text("#!/bin/sh\n")
    mine.chmod(0o755)
    assert runtime.engine_binary(own) == mine


def test_the_users_ollama_settings_do_not_reach_the_apps_engine(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("OLLAMA_CONTEXT_LENGTH", "512")
    monkeypatch.setenv("OLLAMA_HOST", "0.0.0.0:11434")
    env = runtime._engine_env(
        Settings(data_dir=tmp_path, own_engine=True, ollama_base_url="http://127.0.0.1:8743")
    )
    assert env["OLLAMA_HOST"] == "127.0.0.1:8743"
    assert env["OLLAMA_MODELS"] == str(tmp_path / "models")
    assert "OLLAMA_CONTEXT_LENGTH" not in env
    assert env["OLLAMA_NO_CLOUD"] == "1"
    assert runtime._engine_env(Settings(data_dir=tmp_path))["OLLAMA_CONTEXT_LENGTH"] == "512"


def test_another_app_on_the_engines_port_is_noticed(tmp_path: Path) -> None:
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{other.getsockname()[1]}"
        settings = Settings(data_dir=tmp_path, ollama_base_url=address)
        assert not runtime.port_taken(settings)
        other.listen()
        monkey = pytest.MonkeyPatch()
        monkey.setattr(runtime, "engine_reachable", lambda _settings: False)
        assert runtime.port_taken(settings)
        monkey.setattr(runtime, "engine_reachable", lambda _settings: True)
        assert not runtime.port_taken(settings)
        monkey.undo()


def test_two_requests_at_once_start_one_engine(tmp_path: Path, monkeypatch) -> None:
    binary = tmp_path / "engine" / "ollama"
    binary.parent.mkdir()
    binary.write_text("#!/bin/sh\nsleep 30\n")
    binary.chmod(0o755)
    settings = Settings(data_dir=tmp_path, sync_dir=tmp_path / "sync", log_dir=tmp_path / "logs", own_engine=True)
    monkeypatch.setattr(runtime, "engine_reachable", lambda _settings: False)
    launched = []
    popen = subprocess.Popen

    def record(*args, **kwargs):
        launched.append(popen(*args, **kwargs))
        return launched[-1]

    monkeypatch.setattr(runtime.subprocess, "Popen", record)
    threads = [threading.Thread(target=start_engine, args=(settings,)) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    try:
        assert len(launched) == 1
        stop_engine()
        assert launched[0].poll() is not None
    finally:
        for proc in launched:
            if proc.poll() is None:
                proc.kill()
