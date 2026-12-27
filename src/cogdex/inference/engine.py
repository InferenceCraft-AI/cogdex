from cogdex.config import Settings, get_settings
from cogdex.inference.ollama import OllamaClient


class InferenceEngine:
    """Local chat inference via Ollama."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client = OllamaClient(self.settings)

    def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        history: list[dict[str, str]] | None = None,
        max_tokens: int = 512,
        temperature: float | None = None,
        top_p: float | None = None,
    ) -> str:
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        # Prior turns sit between the system prompt and the RAG-backed user message
        # so follow-ups like "make it shorter" still see the draft they refer to.
        for turn in history or []:
            role = turn.get("role")
            content = (turn.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": prompt})
        return self._client.chat(
            messages,
            temperature=temperature,
            top_p=top_p,
            max_tokens=max_tokens,
        )
