# Configuration

All settings are environment variables with a `COGDEX_` prefix, or a `.env` file
in the project root.

| Variable                  | Default                                | Notes                                   |
| ------------------------- | -------------------------------------- | --------------------------------------- |
| `COGDEX_DATA_DIR`         | `~/Library/Application Support/Cogdex` | Database and models live here           |
| `COGDEX_SYNC_DIR`         | `~/Documents/Cogdex_Sync`              | Folder watched by `cogdex sync`         |
| `COGDEX_API_TOKEN`        | generated and printed at startup       | Bearer token for the API                |
| `COGDEX_OLLAMA_BASE_URL`  | `http://127.0.0.1:11434`               | The Mac app sets port 8743              |
| `COGDEX_OWN_ENGINE`       | `false`                                | On in the Mac app: ignore your Ollama   |
| `COGDEX_CHAT_MODEL`       | `qwen3.5:2b-q4_K_M`                    | Any model in `ollama list`              |
| `COGDEX_EMBEDDING_MODEL`  | `embeddinggemma-2:270m`                | Changing this clears the index          |
| `COGDEX_EMBEDDING_DIM`    | `768`                                  | Must match the embedding model          |
| `COGDEX_CHAT_TEMPERATURE` | `0.0`                                  | Raise only if you want creative answers |
| `COGDEX_RETRIEVAL_K`      | `10`                                   | Chunks retrieved per question           |
| `COGDEX_CHUNK_SIZE`       | `512`                                  | Characters per chunk                    |

## Changing the embedding model

Cogdex records which embedding model built the
index. A different model name, a different vector size, or a change to the
task-prefix scheme clears the index so search never mixes incompatible vectors.
Re-ingest afterwards (or let Setup / the folder watcher do it):

```bash
export COGDEX_EMBEDDING_MODEL=nomic-embed-text
export COGDEX_EMBEDDING_DIM=768
ollama pull nomic-embed-text
uv run cogdex ingest ~/Documents/Cogdex_Sync
```
