from cogdex.config import Settings


def test_settings_defaults() -> None:
    settings = Settings()
    assert settings.embedding_dim == 768
    assert settings.embedding_model == "embeddinggemma-2:270m"
    assert settings.chat_model == "qwen3.5:2b-q4_K_M"
    assert settings.inference_backend == "ollama"
    assert settings.ollama_base_url == "http://127.0.0.1:11434"
    assert settings.network_policy == "offline_only"
    assert settings.chat_temperature == 0.0
    assert "Cogdex" in str(settings.data_dir)


def test_resolved_paths() -> None:
    settings = Settings()
    assert settings.resolved_db_path.name == "cogdex.db"
