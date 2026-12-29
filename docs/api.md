# HTTP API

The desktop app and the browser app both use this API. It listens on `127.0.0.1` only. Every request needs
`Authorization: Bearer <token>` except `/health` and the static app itself.

Set `COGDEX_API_TOKEN` yourself, or use the one `cogdex serve` prints.

```bash
COGDEX_API_TOKEN=secret uv run cogdex serve          # 127.0.0.1:8742
COGDEX_API_TOKEN=secret uv run cogdex serve --port 9000
```

Interactive docs at `http://127.0.0.1:8742/docs`. Click **Authorize**, paste your
token, and call any endpoint from the browser. That page lists every endpoint; the
main ones are below.

| Method   | Path             | Purpose                                       |
| -------- | ---------------- | --------------------------------------------- |
| `GET`    | `/health`        | Liveness; no auth                             |
| `POST`   | `/ask`           | RAG answer with citations and sources         |
| `POST`   | `/ingest`        | Index a file or directory                     |
| `GET`    | `/documents`     | Indexed documents with chunk counts           |
| `POST`   | `/documents/preview` | How a document can be shown: page count or text |
| `POST`   | `/documents/page` | One page of a PDF or photo, as a JPEG         |
| `POST`   | `/reindex`       | Read every document again; `path` indexes only that |
| `DELETE` | `/index`         | Clear documents and chunks, keeping facts     |
| `GET`    | `/facts`         | List facts, filter by `subject` / `predicate` |
| `POST`   | `/facts`         | Store a fact                                  |
| `DELETE` | `/facts/{id}`    | Delete one fact                               |
| `DELETE` | `/facts`         | Clear all facts                               |
| `GET`    | `/setup/status`  | Ollama reachability, models pulled, counts    |
| `GET`    | `/sync/jobs`     | Sync queue status, filter by `status`         |

```bash
# Health check, no auth
curl http://127.0.0.1:8742/health
# {"status":"ok","offline":true}

# Index a folder
curl -X POST http://127.0.0.1:8742/ingest \
  -H 'Authorization: Bearer secret' -H 'Content-Type: application/json' \
  -d '{"path":"~/Documents/Cogdex_Sync"}'
# {"path":"/Users/you/Documents/Cogdex_Sync","chunks_indexed":7}

# Ask a question
curl -X POST http://127.0.0.1:8742/ask \
  -H 'Authorization: Bearer secret' -H 'Content-Type: application/json' \
  -d '{"question":"where was my passport issued?","max_tokens":200}'

# Store and read facts
curl -X POST http://127.0.0.1:8742/facts \
  -H 'Authorization: Bearer secret' -H 'Content-Type: application/json' \
  -d '{"subject":"Dylan","predicate":"place_of_issue","object":"Houston"}'

curl 'http://127.0.0.1:8742/facts?subject=Dylan' -H 'Authorization: Bearer secret'
```

Status codes worth handling in a client: `401` missing token, `403` bad token,
`404` path or fact not found, `422` file had no extractable text, `503` Ollama
unreachable.
