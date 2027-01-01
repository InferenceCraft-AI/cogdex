"""Start and provision the local inference engine without exposing it to the UI.

The engine is Ollama. Non-technical clients should only see the friendly
strings here. Cogdex downloads the standalone macOS binary into its own
Application Support folder so the user never visits ollama.com.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import signal
import socket
import subprocess
import tarfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from cogdex.config import Settings, get_settings
from cogdex.inference import progress
from cogdex.inference.ollama import OllamaClient, OllamaError
from cogdex.logs import open_log

# Standalone CLI (~180 MB), not the tray .app. Models are pulled separately.
# Pinned so a new upstream release can't change what new installs get; bump
# both values together after testing.
ENGINE_VERSION = "v0.40.11"
ENGINE_ARCHIVE_URL = (
    f"https://github.com/ollama/ollama/releases/download/{ENGINE_VERSION}/ollama-darwin.tgz"
)
ENGINE_ARCHIVE_SHA256 = "aea7d3f2e32371b7644a6e2ec8d4f26820a0e3965918cce8a46cef3e947f6291"
_WAIT_ATTEMPTS = 40
_WAIT_SECONDS = 0.5
# Engine Cogdex launched itself. Never an Ollama.app the user already had open.
_started_engine: subprocess.Popen | None = None
_start_lock = threading.Lock()


def engine_dir(settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    return settings.data_dir / "engine"


def managed_engine_binary(settings: Settings | None = None) -> Path | None:
    """Ollama binary Cogdex installed under Application Support, if present."""
    root = engine_dir(settings)
    if not root.is_dir():
        return None
    return find_engine_binary(root)


def find_engine_binary(root: Path) -> Path | None:
    """Find an executable named ``ollama`` under ``root`` (extracted archive)."""
    direct = root / "ollama"
    if _is_executable(direct):
        return direct
    for path in root.rglob("ollama"):
        if _is_executable(path):
            return path
    return None


def _is_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def engine_binary(settings: Settings | None = None) -> Path | None:
    """Path to an engine we can launch: Cogdex-managed first, then PATH."""
    settings = settings or get_settings()
    managed = managed_engine_binary(settings)
    if managed is not None or settings.own_engine:
        return managed
    for candidate in (
        shutil.which("ollama"),
        "/opt/homebrew/bin/ollama",
        "/usr/local/bin/ollama",
        str(Path.home() / ".local/bin/ollama"),
        "/Applications/Ollama.app/Contents/Resources/ollama",
    ):
        if not candidate:
            continue
        path = Path(candidate)
        if path.is_file():
            return path
    return None


def engine_app(settings: Settings | None = None) -> Path | None:
    if (settings or get_settings()).own_engine:
        return None
    app = Path("/Applications/Ollama.app")
    return app if app.is_dir() else None


def engine_installed(settings: Settings | None = None) -> bool:
    return engine_binary(settings) is not None or engine_app(settings) is not None


def engine_reachable(settings: Settings | None = None) -> bool:
    client = OllamaClient(settings or get_settings())
    try:
        client.list_models()
    except OllamaError:
        return False
    return True


def _engine_env(settings: Settings) -> dict[str, str]:
    env = os.environ.copy()
    if settings.own_engine:
        # Set for the user's own Ollama, not for this one.
        env = {name: value for name, value in env.items() if not name.startswith("OLLAMA_")}
        # Otherwise it asks ollama.com for suggested models every few hours.
        env["OLLAMA_NO_CLOUD"] = "1"
    env["OLLAMA_MODELS"] = str(settings.resolved_models_dir)
    host = settings.ollama_base_url.replace("https://", "").replace("http://", "")
    env["OLLAMA_HOST"] = host
    return env


def start_engine(settings: Settings | None = None) -> None:
    """Launch the local engine if it is installed. No-op if already running."""
    # Setup and the folder watcher can both ask at once. The second launch would fail,
    # and replace the only record of the first, which then outlived the app.
    with _start_lock:
        _start_engine(settings or get_settings())


def _start_engine(settings: Settings) -> None:
    global _started_engine
    settings.ensure_dirs()
    if _started_engine is not None and _started_engine.poll() is None:
        return
    if engine_reachable(settings):
        return
    binary = engine_binary(settings)
    if binary is not None:
        with open_log(settings, "engine") as log:
            _started_engine = subprocess.Popen(
                [str(binary), "serve"],
                cwd=str(binary.parent),
                env=_engine_env(settings),
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        return

    app = engine_app(settings)
    if app is not None:
        # The user already has Ollama.app. Do not take ownership of it.
        subprocess.Popen(
            ["open", "-a", "Ollama"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def stop_engine() -> None:
    """Stop an engine Cogdex started. Leaves a user's own Ollama.app alone."""
    global _started_engine
    proc = _started_engine
    _started_engine = None
    if proc is None or proc.poll() is not None:
        return
    _stop_process_group(proc)


def _stop_process_group(proc: subprocess.Popen) -> None:
    """SIGTERM the session, then SIGKILL if it is still up after 3 seconds."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        proc.terminate()
    try:
        proc.wait(timeout=3)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        proc.kill()
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass


def wait_until_reachable(settings: Settings | None = None) -> bool:
    for _ in range(_WAIT_ATTEMPTS):
        if engine_reachable(settings):
            return True
        time.sleep(_WAIT_SECONDS)
    return engine_reachable(settings)


def port_taken(settings: Settings | None = None) -> bool:
    """Whether something that is not an engine holds the engine's address."""
    settings = settings or get_settings()
    address = urlsplit(settings.ollama_base_url)
    try:
        with socket.create_connection((address.hostname or "127.0.0.1", address.port or 80), timeout=1):
            return not engine_reachable(settings)
    except OSError:
        return False


def install_engine(settings: Settings | None = None) -> Path:
    """Download the standalone macOS engine into Cogdex's data dir if missing."""
    settings = settings or get_settings()
    settings.ensure_dirs()
    dest = engine_dir(settings)
    dest.mkdir(parents=True, exist_ok=True)

    existing = find_engine_binary(dest)
    if existing is not None:
        return existing

    url = os.environ.get("COGDEX_ENGINE_ARCHIVE_URL", ENGINE_ARCHIVE_URL)
    expected = os.environ.get(
        "COGDEX_ENGINE_ARCHIVE_SHA256",
        ENGINE_ARCHIVE_SHA256 if url == ENGINE_ARCHIVE_URL else "",
    )
    archive = dest / "engine.tgz"
    digest = hashlib.sha256()
    try:
        with httpx.Client(follow_redirects=True, timeout=600.0) as client:
            with client.stream("GET", url) as response:
                response.raise_for_status()
                total = int(getattr(response, "headers", {}).get("content-length") or 0)
                received = 0
                progress.report("engine", received, total)
                with archive.open("wb") as handle:
                    for chunk in response.iter_bytes(1024 * 256):
                        digest.update(chunk)
                        handle.write(chunk)
                        received += len(chunk)
                        progress.report("engine", received, total)
    except httpx.HTTPError as exc:
        archive.unlink(missing_ok=True)
        progress.clear()
        raise OllamaError(
            "Cogdex could not download the private engine. "
            "Check your internet connection and try again."
        ) from exc
    except BaseException:
        progress.clear()
        raise

    if expected and digest.hexdigest() != expected.lower():
        archive.unlink(missing_ok=True)
        progress.clear()
        raise OllamaError(
            "The private engine download was incomplete or changed. "
            "Check your internet connection and try again."
        )

    try:
        with tarfile.open(archive) as tar:
            tar.extractall(dest, filter="data")
    except (tarfile.TarError, OSError) as exc:
        raise OllamaError(
            "Cogdex could not finish installing the private engine. Try again."
        ) from exc
    finally:
        archive.unlink(missing_ok=True)
        progress.clear()

    for path in dest.rglob("ollama"):
        if path.is_file():
            path.chmod(0o755)

    binary = find_engine_binary(dest)
    if binary is None:
        raise OllamaError(
            "Cogdex could not finish installing the private engine. Try again."
        )
    binary.chmod(0o755)
    return binary


def ensure_engine_running(settings: Settings | None = None) -> bool:
    """Return True if the engine answers HTTP after an optional start."""
    settings = settings or get_settings()
    if engine_reachable(settings):
        return True
    if not engine_installed(settings):
        return False
    start_engine(settings)
    return wait_until_reachable(settings)


def ensure_models(settings: Settings | None = None) -> list[str]:
    """Pull any missing chat/embedding models. Returns roles that were downloaded."""
    settings = settings or get_settings()
    client = OllamaClient(settings)
    available = client.list_models()
    pulled: list[str] = []
    wanted = (("chat", settings.chat_model), ("embedding", settings.embedding_model))
    for role, name in wanted:
        if client.model_present(name, available):
            continue
        progress.report(role, 0, 0)
        try:
            client.pull(name, on_progress=lambda done, total: progress.report(role, done, total))
        finally:
            progress.clear()
        pulled.append(role)
        available = client.list_models()
    return pulled


_DISK_FULL = re.compile(r"no space left|disk quota|not enough space")
_ENGINE_TOO_OLD = re.compile(r"\b412\b|newer version of ollama")
_NETWORK = re.compile(
    r"no such host|dial tcp|timed? ?out|timeout|connection (?:reset|refused)|tls|"
    r"network|max retries|disconnected|\beof\b"
)


def friendly_engine_error(exc: BaseException, *, downloading: bool = False) -> str:
    """User-facing copy for API/UI: what went wrong, and what to do about it.

    ``downloading`` is set during setup, where a dropped connection is the user's
    internet and not the engine on this Mac.
    """
    text = str(exc).lower()
    if _DISK_FULL.search(text):
        return "This Mac is out of space. Free up about 5 GB, then try again."
    if _ENGINE_TOO_OLD.search(text) and not get_settings().own_engine:
        # The one case that has to name Ollama: the user installed it, and only
        # they can update it.
        return (
            "The Ollama app on this Mac is too old for Cogdex. "
            "Update Ollama, or quit it and reopen Cogdex, then try again."
        )
    if "could not download" in text or "internet" in text:
        return str(exc)
    if downloading and "cannot reach" not in text:
        if _NETWORK.search(text):
            return "The download stopped. Check your internet connection, then try again."
        return "The download didn’t finish. Try again. If it keeps failing, report a problem in Settings."
    if "cannot reach" in text or "connect" in text:
        if not engine_installed():
            return "Cogdex still needs its one-time download. Open Settings and choose Finish setup."
        return "Cogdex isn’t ready yet. Give it a minute, then try again."
    if "pull" in text or "no embeddings" in text or "empty chat" in text or "not found" in text:
        return "Cogdex still needs its one-time download. Open Settings and choose Finish setup."
    if "timed out" in text:
        return "That took too long. Try again, or ask a shorter question."
    return "Something went wrong while looking through your documents. Try again in a moment."


def status_message(
    *,
    installed: bool,
    reachable: bool,
    models_ready: bool,
) -> str:
    if reachable and models_ready:
        return "Ready. Your documents never leave this Mac."
    if not installed:
        return (
            "Downloading what Cogdex needs. This needs the internet once "
            "(about 180 MB, then the assistant)."
        )
    if not reachable:
        return "Starting Cogdex…"
    return "Downloading the assistant. This can take a few minutes and needs the internet once."
