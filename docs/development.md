# Development

```bash
uv run pytest                          # full suite
uv run pytest tests/test_api.py -v     # one file
uv run ruff check src tests            # lint
uv run ruff check src tests --fix
```

Tests mock Ollama, so they run without the daemon.

GitHub Actions runs `uv run pytest` and the desktop TypeScript tests on every push
and pull request. See `.github/workflows/tests.yml`.

## Desktop app

```bash
cd desktop
npm install
npm run tauri:dev
```

Dev builds start the backend with `uv run cogdex serve` from this repo. The
bundled Python interpreter is only used in a production `.app`.

To build a distributable app, see [Releasing](releasing.md).

## Project layout

```
cogdex/
├── src/cogdex/
│   ├── cli.py              # chat, ingest, reindex, reset, remember, facts, reviews, sync, notify, serve, …
│   ├── api.py              # FastAPI app bound to 127.0.0.1, also serves the web app
│   ├── web/                # Browser SPA: index.html, app.js, styles.css (no build step)
│   ├── api_models.py       # Request/response schemas
│   ├── agent.py            # Dual-memory RAG orchestrator
│   ├── config.py           # Settings via COGDEX_* env vars
│   ├── dates.py            # Parses dates in context, precomputes ages/expiry
│   ├── mrz.py              # Decodes passport machine-readable zones
│   ├── expiry.py           # Finds expiry dates in documents
│   ├── extract.py          # Pulls fields for you to confirm (review.py)
│   ├── people.py           # Works out whose document a question is about
│   ├── db/
│   │   ├── connection.py   # SQLite + sqlite-vec bootstrap, WAL, dim migration
│   │   └── schema.sql      # facts, reminders, sync_jobs, documents, settings
│   ├── memory/
│   │   ├── semantic.py     # Chunk, OCR, embed, search
│   │   ├── episodic.py     # Structured fact storage
│   │   └── vector_store.py # Interface for a future backend swap
│   ├── inference/
│   │   ├── engine.py       # Chat wrapper
│   │   ├── ollama.py       # Ollama HTTP client (embed + chat)
│   │   └── runtime.py      # Downloads and runs the app's private engine
│   ├── sync/worker.py      # Watchdog + ingest queue
│   ├── notify/             # Expiry notifications and background checker
│   └── setup/wizard.py     # Hardware profile + model hints
├── desktop/                # Tauri 2 + React Mac app
├── docs/
├── evals/                  # Answer-quality questions over fictional documents
├── scripts/                # Build and release
├── tests/
├── pyproject.toml
└── README.md
```
