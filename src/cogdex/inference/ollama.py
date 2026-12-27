"""Ollama HTTP client for local embeddings and chat."""

from __future__ import annotations

import logging
import threading

import httpx

from cogdex.config import Settings, get_settings

logger = logging.getLogger(__name__)

# How long the questions must pause before the model is reloaded to free memory.
IDLE_SECONDS = 4.0

# Memory the llama.cpp engine keeps per token it has read. Ollama does not report
# this growth, so it is estimated: 2,615-token prompts added 88 MB each (2B model).
CACHE_GB_PER_TOKEN = 3.5e-5

# Tokens each model has read since it was last reloaded.
_tokens_read: dict[str, int] = {}
_trim_lock = threading.Lock()
_idle_timer: threading.Timer | None = None


def _cancel_idle_trim() -> None:
    """A question has arrived, so the pause the timer was waiting for did not happen."""
    with _trim_lock:
        if _idle_timer is not None:
            _idle_timer.cancel()


class OllamaError(RuntimeError):
    """Raised when Ollama is unreachable or returns an error."""


class OllamaClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.base_url = self.settings.ollama_base_url.rstrip("/")

    def _request(self, path: str, payload: dict) -> dict:
        url = f"{self.base_url}{path}"
        try:
            response = httpx.post(url, json=payload, timeout=120.0)
        except httpx.ConnectError as exc:
            raise OllamaError(
                f"Cannot reach Ollama at {self.base_url}. Start it with `ollama serve`."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaError(f"Ollama request failed: {exc}") from exc

        if response.status_code >= 400:
            detail = response.text.strip() or response.reason_phrase
            raise OllamaError(f"Ollama error ({response.status_code}): {detail}")
        return response.json()

    def list_models(self) -> list[str]:
        """Names of every model Ollama has pulled locally."""
        url = f"{self.base_url}/api/tags"
        try:
            response = httpx.get(url, timeout=10.0)
        except httpx.ConnectError as exc:
            raise OllamaError(
                f"Cannot reach Ollama at {self.base_url}. Start it with `ollama serve`."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaError(f"Ollama request failed: {exc}") from exc

        if response.status_code >= 400:
            raise OllamaError(f"Ollama error ({response.status_code}): {response.text.strip()}")
        return [model["name"] for model in response.json().get("models", []) if model.get("name")]

    def model_present(self, wanted: str, available: list[str] | None = None) -> bool:
        """Ollama reports 'llama3.2:latest' for a model configured as 'llama3.2'.

        The size after the colon has to match: qwen3.5:4b is not qwen3.5:2b, and
        treating it as such would skip a download that chat then fails without.
        """
        names = available if available is not None else self.list_models()
        return wanted in names or (":" not in wanted and f"{wanted}:latest" in names)

    def pull(self, model: str, timeout: float = 3600.0) -> None:
        """Download a model. Blocks until Ollama finishes (can take several minutes)."""
        url = f"{self.base_url}/api/pull"
        try:
            response = httpx.post(
                url,
                json={"model": model, "name": model, "stream": False},
                timeout=timeout,
            )
        except httpx.ConnectError as exc:
            raise OllamaError(
                f"Cannot reach Ollama at {self.base_url}. Start it with `ollama serve`."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaError(f"Ollama request failed: {exc}") from exc

        if response.status_code >= 400:
            detail = response.text.strip() or response.reason_phrase
            raise OllamaError(f"Ollama error ({response.status_code}): {detail}")

        payload = response.json() if response.content else {}
        if payload.get("error"):
            raise OllamaError(str(payload["error"]))

    def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        if not texts:
            return []
        model = model or self.settings.embedding_model
        data = self._request(
            "/api/embed",
            {"model": model, "input": texts},
        )
        embeddings = data.get("embeddings")
        if not embeddings:
            raise OllamaError(
                f"Ollama returned no embeddings for model '{model}'. "
                f"Pull it with `ollama pull {model}`."
            )
        return embeddings

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        top_p: float | None = None,
        max_tokens: int = 512,
    ) -> str:
        model = model or self.settings.chat_model
        options: dict = {
            "temperature": self.settings.chat_temperature if temperature is None else temperature,
            "top_p": self.settings.chat_top_p if top_p is None else top_p,
            "num_predict": max_tokens,
            "num_ctx": self.settings.num_ctx,
        }
        _cancel_idle_trim()
        data = self._request(
            "/api/chat",
            {
                "model": model,
                "messages": messages,
                "stream": False,
                # Thinking models (Qwen 3.5) otherwise spend seconds reasoning before
                # every answer. Models without thinking ignore it.
                "think": False,
                "options": options,
            },
        )
        tokens = data.get("prompt_eval_count", 0) + data.get("eval_count", 0)
        with _trim_lock:
            _tokens_read[model] = _tokens_read.get(model, 0) + tokens
        self._schedule_trim(model)
        message = data.get("message") or {}
        content = (message.get("content") or "").strip()
        if not content:
            raise OllamaError(
                f"Ollama returned an empty chat response for model '{model}'. "
                f"Pull it with `ollama pull {model}`."
            )
        return content

    def _schedule_trim(self, model: str) -> None:
        """Check the model's memory now, and again once the questions pause."""
        global _idle_timer
        limit = self.settings.chat_cache_limit_gb
        if limit <= 0:
            return
        with _trim_lock:
            if _idle_timer is not None:
                _idle_timer.cancel()
            _idle_timer = threading.Timer(IDLE_SECONDS, self.trim_cache, (model, limit))
            _idle_timer.daemon = True
            _idle_timer.start()
        threading.Thread(target=self.trim_cache, args=(model, limit * 2), daemon=True).start()

    def trim_cache(self, model: str, limit_gb: float) -> bool:
        """Reload the model if its prompt cache has outgrown the limit."""
        try:
            grown = self._cache_gb(model)
            if grown is None or grown <= limit_gb:
                return False
            load = {"model": model, "messages": [], "stream": False}
            # Ollama lets a request in progress finish before it unloads.
            self._request("/api/chat", {**load, "keep_alive": 0})
            with _trim_lock:
                _tokens_read[model] = 0
            self._request("/api/chat", {**load, "options": {"num_ctx": self.settings.num_ctx}})
        except (OllamaError, httpx.HTTPError, ValueError, KeyError):
            logger.warning("Could not free the chat model's memory", exc_info=True)
            return False
        logger.info("Reloaded %s to free %.1f GB", model, grown)
        return True

    def _cache_gb(self, model: str) -> float | None:
        """How much memory the loaded model's saved prompts take, or None if unloaded."""

        def find(path: str) -> dict | None:
            models = httpx.get(f"{self.base_url}{path}", timeout=5.0).json().get("models", [])
            names = {model, f"{model}:latest"}
            return next((m for m in models if m.get("name") in names), None)

        loaded = find("/api/ps")
        if not loaded:
            with _trim_lock:
                _tokens_read[model] = 0
            return None
        if loaded.get("runner") != "mlx":
            with _trim_lock:
                return _tokens_read.get(model, 0) * CACHE_GB_PER_TOKEN
        stored = find("/api/tags")
        return (loaded["size"] - stored["size"]) / 1e9 if stored else None
