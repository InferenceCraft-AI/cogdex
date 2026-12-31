import httpx
import pytest

from cogdex.config import Settings
from cogdex.inference.engine import InferenceEngine
from cogdex.inference.ollama import OllamaClient, OllamaError


class FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)
        self.reason_phrase = "error"
        self.content = b"{}" if payload else b""

    def json(self) -> dict:
        return self._payload


def _fake_pull_stream(monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> None:
    class Stream:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def iter_lines(self):
            return iter(lines)

    def fake_stream(method, url, json=None, timeout=None):
        assert url.endswith("/api/pull")
        assert json["name"] == "llama3.2"
        assert json["stream"] is True
        return Stream()

    monkeypatch.setattr(httpx, "stream", fake_stream)


def test_ollama_pull_reports_bytes_across_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_pull_stream(
        monkeypatch,
        [
            '{"status":"pulling manifest"}',
            '{"status":"pulling a","digest":"a","total":100,"completed":40}',
            '{"status":"pulling b","digest":"b","total":10}',
            '{"status":"pulling a","digest":"a","total":100,"completed":100}',
            '{"status":"success"}',
        ],
    )
    seen: list[tuple[int, int]] = []
    OllamaClient(Settings()).pull("llama3.2", on_progress=lambda *p: seen.append(p))
    assert seen == [(40, 100), (40, 110), (100, 110)]


@pytest.mark.parametrize(
    "lines",
    [['{"status":"pulling manifest"}'], ['{"error":"no space left on device"}']],
)
def test_ollama_pull_fails_unless_it_finishes(
    monkeypatch: pytest.MonkeyPatch, lines: list[str]
) -> None:
    _fake_pull_stream(monkeypatch, lines)
    with pytest.raises(OllamaError):
        OllamaClient(Settings()).pull("llama3.2")


def test_model_present_ignores_latest_tag() -> None:
    client = OllamaClient(Settings())
    assert client.model_present("llama3.2", ["llama3.2:latest"])
    assert not client.model_present("llama3.2", ["mistral:latest"])


def test_ollama_embed(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(ollama_base_url="http://127.0.0.1:11434")
    client = OllamaClient(settings)

    def fake_post(url, json=None, timeout=None):
        assert url.endswith("/api/embed")
        assert json["model"] == "embeddinggemma-2:270m"
        assert json["input"] == ["hello"]
        return FakeResponse({"embeddings": [[0.1, 0.2, 0.3]]})

    monkeypatch.setattr(httpx, "post", fake_post)
    vectors = client.embed(["hello"])
    assert vectors == [[0.1, 0.2, 0.3]]


def test_ollama_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(chat_model="llama3.2")
    client = OllamaClient(settings)

    def fake_post(url, json=None, timeout=None):
        assert url.endswith("/api/chat")
        assert json["model"] == "llama3.2"
        assert json["stream"] is False
        return FakeResponse({"message": {"role": "assistant", "content": "  hi there  "}})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.chat([{"role": "user", "content": "hello"}]) == "hi there"


def test_ollama_chat_sends_a_fixed_context_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """Left unset, the engine uses 4096 and drops the system prompt on overflow."""
    sent: list[dict] = []

    def fake_post(url, json=None, timeout=None):
        sent.append(json["options"])
        return FakeResponse({"message": {"role": "assistant", "content": "ok"}})

    monkeypatch.setattr(httpx, "post", fake_post)
    OllamaClient(Settings()).chat([{"role": "user", "content": "a"}])
    OllamaClient(Settings(num_ctx=16384)).chat([{"role": "user", "content": "b"}], max_tokens=64)

    assert sent[0]["num_ctx"] == 8192
    assert sent[1]["num_ctx"] == 16384


def test_ollama_connect_error(monkeypatch: pytest.MonkeyPatch) -> None:
    client = OllamaClient(Settings())

    def boom(*_args, **_kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", boom)
    with pytest.raises(OllamaError, match="Cannot reach Ollama"):
        client.embed(["x"])


def test_inference_engine_generate(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = InferenceEngine(Settings())

    def fake_chat(messages, **_kwargs):
        assert messages[0]["role"] == "system"
        assert messages[1]["role"] == "user"
        assert messages[1]["content"] == "what is 2+2?"
        return "4"

    monkeypatch.setattr(engine._client, "chat", fake_chat)
    assert engine.generate("what is 2+2?", system="be brief") == "4"


def test_inference_engine_passes_history(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = InferenceEngine(Settings())

    def fake_chat(messages, **_kwargs):
        assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
        assert messages[1]["content"] == "draft an email"
        assert messages[2]["content"] == "here is a draft"
        assert messages[3]["content"] == "CONTEXT\n\nQUESTION:\nchange the tone"
        return "warmer draft"

    monkeypatch.setattr(engine._client, "chat", fake_chat)
    assert (
        engine.generate(
            "CONTEXT\n\nQUESTION:\nchange the tone",
            system="be helpful",
            history=[
                {"role": "user", "content": "draft an email"},
                {"role": "assistant", "content": "here is a draft"},
            ],
        )
        == "warmer draft"
    )


@pytest.mark.parametrize(
    ("runner", "loaded_gb", "reloads"),
    [("mlx", 7.6, True), ("mlx", 4.4, False), ("llamacpp", 7.6, False)],
)
def test_trim_reloads_only_a_grown_mlx_model(
    monkeypatch: pytest.MonkeyPatch, runner: str, loaded_gb: float, reloads: bool
) -> None:
    sent: list[dict] = []

    def fake_get(url, timeout=None):
        size = loaded_gb if url.endswith("/api/ps") else 4.0
        return FakeResponse({"models": [{"name": "m:4b", "size": size * 1e9, "runner": runner}]})

    def fake_post(url, json=None, timeout=None):
        sent.append(json)
        return FakeResponse({"done": True})

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "post", fake_post)
    assert OllamaClient(Settings()).trim_cache("m:4b", 1.0) is reloads
    if reloads:
        assert sent[0]["keep_alive"] == 0
        assert sent[1]["options"]["num_ctx"] == 8192
    else:
        assert sent == []


def test_trim_failure_is_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args, **_kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "get", boom)
    assert OllamaClient(Settings()).trim_cache("m:4b", 1.0) is False


def test_another_size_of_the_same_model_is_not_present() -> None:
    client = OllamaClient(Settings())
    assert not client.model_present("qwen3.5:2b-q4_K_M", ["qwen3.5:4b"])
    assert client.model_present("qwen3.5:2b-q4_K_M", ["qwen3.5:4b", "qwen3.5:2b-q4_K_M"])


def test_trim_counts_tokens_on_the_engine_that_hides_its_growth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cogdex.inference import ollama

    def fake_get(url, timeout=None):
        return FakeResponse({"models": [{"name": "m:2b", "size": 2e9, "runner": "llamacpp"}]})

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "post", lambda *_a, **_k: FakeResponse({"done": True}))
    monkeypatch.setattr(ollama, "_tokens_read", {"m:2b": 10_000})
    client = OllamaClient(Settings())
    assert client.trim_cache("m:2b", 0.5) is False
    ollama._tokens_read["m:2b"] = 20_000
    assert client.trim_cache("m:2b", 0.5) is True
    assert client.trim_cache("m:2b", 0.5) is False
