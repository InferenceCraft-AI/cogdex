import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="COGDEX_", env_file=".env", extra="ignore")

    data_dir: Path = Path.home() / "Library" / "Application Support" / "Cogdex"
    db_path: Path | None = None
    sync_dir: Path = Path.home() / "Documents" / "Cogdex_Sync"
    models_dir: Path | None = None
    # The desktop app writes backend.log here too; keep the path in step with backend.rs.
    log_dir: Path = Path.home() / "Library" / "Logs" / "Cogdex"

    inference_backend: str = "ollama"
    ollama_base_url: str = "http://127.0.0.1:11434"
    # The Mac app turns this on, with a port of its own (see backend.rs): use only the
    # engine Cogdex downloaded, and never an Ollama the user installed themselves.
    own_engine: bool = False
    chat_model: str = "qwen3.5:2b-q4_K_M"
    embedding_model: str = "embeddinggemma-2:270m"
    embedding_dim: int = 768
    # Bump when the prefixes sent to the embedding model change. An index built
    # under an older value is wiped on open so search does not mix schemes.
    embedding_prompts: str = "1"

    api_host: str = "127.0.0.1"
    api_port: int = 8742
    api_token: str = ""

    # Chunks are small, so ten of them is only ~5KB of context. Fewer than this and
    # a value stated once in a long document loses its place to the boilerplate
    # around it that echoes the question's wording.
    retrieval_k: int = 10
    # sqlite-vec always returns a top-k. Above this distance the "matches" are noise
    # (off-topic questions land around ~0.95). Real hits on this corpus sit under
    # ~0.85. Keyword hits are not filtered by this — they carry their own signal.
    retrieval_max_distance: float = 0.90
    chunk_size: int = 512
    chunk_overlap: int = 102  # ~20% of chunk_size
    chat_temperature: float = 0.0
    chat_top_p: float = 0.9
    # Tokens the chat model reads per request. The engine's 4096 default is nearly
    # filled by one question (~3.3K) and it silently drops the oldest text — the
    # system prompt — when a conversation overflows. 8192 fits the worst case
    # (rules + 10 chunks + 6 turns + a 512-token reply) for ~0.7 GB more memory.
    # Every request must send the same value: a change reloads the model (~7 s).
    num_ctx: int = 8192
    # Ollama keeps a copy of every prompt it has read (about 90 MB each on the 2B
    # model) and holds up to 8 GB of them while the model is loaded. Past this much
    # growth the model is reloaded (~1 s), after a pause in the questions when
    # possible and at once past double. 0 turns it off.
    chat_cache_limit_gb: float = 0.5

    network_policy: str = "offline_only"  # offline_only | setup_download | manual_import

    # macOS notifications before documents expire, checked at startup and then
    # every expiry_check_hours while the backend runs.
    expiry_notifications: bool = True
    expiry_check_hours: float = 6.0

    # Keep the index in step with the sync folder (adds, edits, deletes, moves)
    # while the server runs.
    watch_sync_dir: bool = True

    @property
    def resolved_db_path(self) -> Path:
        return self.db_path or (self.data_dir / "cogdex.db")

    @property
    def resolved_models_dir(self) -> Path:
        return self.models_dir or (self.data_dir / "models")

    @property
    def resolved_api_token_path(self) -> Path:
        """Local file the desktop app reads when attaching to an existing serve."""
        return self.data_dir / "api_token"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.resolved_models_dir.mkdir(parents=True, exist_ok=True)
        self.sync_dir.mkdir(parents=True, exist_ok=True)

    def persist_api_token(self, token: str) -> Path:
        """Write the bearer token for local clients (mode 600)."""
        self.ensure_dirs()
        path = self.resolved_api_token_path
        path.write_text(token.strip() + "\n", encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return path


def get_settings() -> Settings:
    return Settings()
