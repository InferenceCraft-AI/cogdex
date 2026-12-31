# System Architecture & Technical Design Document: Cogdex

> **Tagline:** *Index your mind. Offline.*  
> **Repository:** `cogdex` (this tree is the **backend**)  
> **Version:** `0.1.0`  
> **Target platform:** macOS (Apple Silicon–oriented; OCR/`textutil`/`osascript` assume macOS)  
> **Storage:** `~/Library/Application Support/Cogdex/cogdex.db`  
> **Local API:** `http://127.0.0.1:8742`  
> **Inference:** Ollama at `http://127.0.0.1:11434`

---

## 1. Executive Summary & Design Principles

**Cogdex** is a local-first personal AI agent with dual memory:

- **Semantic RAG** — ingested files become searchable chunks (vector + keyword).
- **Episodic memory** — explicit subject / predicate / object facts injected into chat prompts.

Everything runs on the machine. Documents are chunked and embedded into SQLite; chat and embeddings go through a local Ollama daemon. No prompt, document, embedding, or query is sent to a cloud API by design.

### Core design principles

1. **Zero-egress privacy.** Offline by default. The API binds to localhost. `network_policy` is reported on `/health` today; it is not yet a hard network firewall.
2. **Deterministic pre/post-processing over LLM inference.** Small local models mishandle date arithmetic, messy OCR, and citations. Cogdex computes ages/expiry (`dates.py`), decodes passport MRZ (`mrz.py`), and attaches citations in Python after generation.
3. **Single-store simplicity.** Structured data and vectors live in one SQLite database via `sqlite-vec` (plus FTS5 for keyword search).
4. **Decoupled clients.** A FastAPI core exposes a Bearer-authenticated localhost API for the browser SPA today and a Tauri desktop app later. The CLI uses the same Python libraries **directly** (not HTTP) for chat, ingest, and facts.

---

## 2. System Architecture

### 2.1 Layers (as implemented)

```text
┌────────────────────────────────────────────────────────────────────────┐
│                         INTERFACE LAYER (today)                        │
│  ┌─────────────────────┐  ┌────────────────────┐  ┌─────────────────┐  │
│  │ CLI (direct libs)   │  │ Browser SPA /app/  │  │ curl / OpenAPI  │  │
│  └──────────┬──────────┘  └─────────┬──────────┘  └────────┬────────┘  │
└─────────────┼───────────────────────┼──────────────────────┼───────────┘
              │ in-process            │ HTTP + Bearer (127.0.0.1)         │
┌─────────────▼───────────────────────▼──────────────────────▼───────────┐
│                      FASTAPI + AGENT CORE                              │
│  agent.py · api.py · SemanticMemory · EpisodicMemory · sync worker     │
└─────────────┬───────────────────────────────┬──────────────────────────┘
              │                               │
┌─────────────▼──────────────┐  ┌─────────────▼──────────────────────────┐
│ DETERMINISTIC PROCESSORS   │  │ STORAGE & LOCAL INFERENCE              │
│ Apple Vision OCR (ocrmac)  │  │ SQLite + sqlite-vec + FTS5             │
│ macOS textutil             │  │   documents, chunks, chunks_fts,       │
│ MRZ (TD3 passport)         │  │   facts, sync_jobs, reminders, settings│
│ Date engine (age/expiry)   │  │ Ollama: chat + EmbeddingGemma 2 (768)  │
└────────────────────────────┘  └────────────────────────────────────────┘
```

**Planned (not built):** Tauri desktop UI sitting on the same HTTP API; it will replace the browser SPA as the primary GUI.

### 2.2 Key modules

| Path | Responsibility |
|------|----------------|
| `agent.py` | Dual-memory orchestrator: retrieve → prompt → generate → cite; chitchat short-circuit; history trim |
| `memory/semantic.py` | Ingest (read/OCR/MRZ/chunk/embed) + hybrid retrieval |
| `memory/episodic.py` | Fact CRUD + `format_for_prompt` |
| `memory/vector_store.py` | Unused ABC stub for a future backend swap |
| `inference/ollama.py` | Embed / chat / list models (non-streaming chat) |
| `dates.py` / `mrz.py` | Deterministic date math and TD3 MRZ decode |
| `db/connection.py` + `schema.sql` | WAL SQLite, vec0 + FTS bootstrap, dim migration |
| `api.py` / `api_models.py` | HTTP surface |
| `cli.py` | All CLI subcommands |
| `sync/worker.py` | Watchdog enqueue + job processor |
| `notify/ticker.py` | Reminder helpers (no serve/CLI loop yet) |
| `web/` | Same-origin SPA (HTML/CSS/JS, no bundler) |

---

## 3. Product Surfaces

### 3.1 CLI (`uv run cogdex …`)

| Command | Behavior |
|---------|----------|
| `chat` | Interactive REPL; in-process history; prints computed citations |
| `ingest <path>` | Index file or directory tree |
| `reindex [path]` | Read every document again (keeps facts); a path replaces the index; confirm unless `--yes` |
| `reset` / `reset --index` | Wipe resettable tables, or index only; then `VACUUM` |
| `remember` / `facts` / `forget` | Episodic fact CRUD |
| `db [table]` | Table overview / row dump |
| `sync` | Watch sync folder + process `sync_jobs` |
| `setup` | Hardware + configured Ollama models |
| `serve [--port]` | Uvicorn; prints UI URL with `#token=…` |

### 3.2 HTTP API

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| `GET` | `/` | — | Redirect → `/app/` |
| `GET` | `/health` | no | `{status, offline}` |
| `POST` | `/ask` | yes | Answer + citations + source chunks (+ optional history) |
| `POST` | `/ingest` | yes | Index a path |
| `GET` | `/documents` | yes | Indexed docs + chunk counts |
| `POST` | `/reindex` | yes | Read every document again |
| `DELETE` | `/index` | yes | Clear documents/chunks only |
| `GET`/`POST` | `/facts` | yes | List / store |
| `DELETE` | `/facts/{id}`, `/facts` | yes | Delete one / all |
| `GET` | `/setup/status` | yes | Ollama, models, paths, counts |
| `GET` | `/sync/jobs` | yes | Queue rows |
| Static | `/app/*` | no* | Browser SPA |
| Docs | `/docs` | — | OpenAPI |

\*Static assets are unauthenticated; API calls from the SPA send the Bearer token.

### 3.3 Browser SPA (`/app/`)

Three views sharing the localhost API:

1. **Chat** — `/ask` with thread history; citation chips; new-chat control  
2. **Memory & Index** — Files (ingest / rebuild / clear) + Memory (About / Label / Value → facts)  
3. **Setup** — Ollama reachability, models, db/sync paths  

Token arrives in the URL fragment (`#token=…`), is stored in `localStorage`, and is never sent back as a query param.

---

## 4. Data Model

**Database:** `~/Library/Application Support/Cogdex/cogdex.db` (WAL: `-wal` / `-shm`).

### Relational (`schema.sql`)

| Table | Role |
|-------|------|
| `documents` | `path` UNIQUE, `content_hash`, `indexed_at` |
| `facts` | subject / predicate / object, confidence; optional `source_msg_id`, `supersedes_id`, `expires_at` (columns exist; UI/CLI do not drive supersede/expiry yet) |
| `sync_jobs` | path UNIQUE; status `pending \| processing \| done \| error` |
| `reminders` | title / body / due_at / status — schema + helpers only |
| `settings` | key/value (e.g. embedding dimension) |

### Vectors & keyword index (`connection.py`)

```sql
CREATE VIRTUAL TABLE chunks USING vec0(
  embedding float[N],
  +content TEXT,
  +source_path TEXT,
  +chunk_index INTEGER,
  +content_hash TEXT
);
CREATE VIRTUAL TABLE chunks_fts USING fts5(
  content, tokenize='unicode61 remove_diacritics 2'
);
```

- Embedding dimension mismatch or missing `+content` → drop `chunks` (+ FTS), clear `documents`, recreate.
- FTS is kept in sync manually on ingest (no triggers on vec0).
- **Semantic memory** = `documents` + `chunks` + `chunks_fts`.  
- **Episodic memory** = `facts` (manual today).

---

## 5. Ingest Pipeline

| Kind | Extensions | How text is obtained |
|------|------------|----------------------|
| Plain text | `.txt`, `.md`, `.markdown` | UTF-8 |
| PDF | `.pdf` | PDFium text layer; else rasterize @ 300 DPI → Apple Vision OCR |
| Images | `.png`, `.jpg`, `.jpeg`, `.webp`, `.tif`, `.tiff`, `.heic`, `.heif` | Apple Vision; values are put back beside their labels (`scan.py`) |
| Office | `.doc`, `.docx`, `.rtf`, `.odt` | `/usr/bin/textutil -convert txt` (no OCR fallback) |
| Spreadsheets, slides, email, web | `.xlsx`, `.csv`, `.tsv`, `.pptx`, `.eml`, `.html`, `.htm` | Standard library only (`office.py`) |

Flow for a file:

1. Read / OCR / `textutil` → optional OCR cleanup → **MRZ prepend** (TD3 passport lines if present).  
2. SHA-256 content hash; skip if unchanged.  
3. Chunk with overlap (`chunk_size=512`, `chunk_overlap=102`).  
4. Embed via Ollama (`embeddinggemma-2:270m`, 768-dim).  
5. Write vec0 + FTS; upsert `documents`.

Directory walks skip unsupported files and common junk dirs (`.git`, `node_modules`, …). Empty-text single-file ingest errors; empty files in a tree are skipped. Scanned `.doc` wrappers with no text layer come back empty from `textutil` — export as PDF/images instead.

---

## 6. RAG / Chat Pipeline

```text
question (+ prior user message if history)
        │
        ▼
embed(query) → vec0 pool → drop distance > retrieval_max_distance (0.90)
FTS5 OR-query (stopwords stripped) → BM25
identity scoring (given / full name vs surname-only)
        │
        ▼
RRF fuse → optional identity post-filter
        │
        ▼
prompt: TODAY
      + <document source="…"> blocks (per-chunk DATE REFERENCE)
      + Known facts (≤10) + facts DATE REFERENCE
      + QUESTION
        │
        ▼
Ollama chat (temperature 0.0 default) + system prompt
        │
        ▼
cite(answer, chunks): identifiers ∩ chunk text, else filename word overlap;
        empty citations if answer is "I do not know."
```

Notable behaviors:

- **Defaults:** `retrieval_k=10`; vector pool `max(k*4, 20)`.  
- **Chitchat short-circuit:** On empty history, bare greetings / help / identity questions skip retrieval and return a fixed reply.  
- **Generative empty context:** Draft/rewrite/brainstorm may proceed with no documents; record lookups with no useful context answer exactly `"I do not know."`  
- **History:** Last 6 turns; follow-up retrieval query = prior user message + current question.  
- **Citations are computed**, not trusted from the model text.

---

## 7. Configuration

`Settings` via `pydantic-settings`, env prefix `COGDEX_`, optional `.env`:

| Variable | Default | Notes |
|----------|---------|-------|
| `DATA_DIR` | `~/Library/Application Support/Cogdex` | |
| `DB_PATH` | `{data_dir}/cogdex.db` | |
| `SYNC_DIR` | `~/Documents/Cogdex_Sync` | |
| `MODELS_DIR` | `{data_dir}/models` | Created; unused by the Ollama path |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | |
| `CHAT_MODEL` | `qwen3.5:2b-q4_K_M` | Prefer a stronger local model for RAG quality |
| `EMBEDDING_MODEL` | `embeddinggemma-2:270m` | |
| `EMBEDDING_DIM` | `768` | |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8742` | |
| `API_TOKEN` | `""` | Generated at `serve` if unset |
| `RETRIEVAL_K` | `10` | |
| `RETRIEVAL_MAX_DISTANCE` | `0.90` | Filters vector hits only |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `512` / `102` | |
| `CHAT_TEMPERATURE` / `CHAT_TOP_P` | `0.0` / `0.9` | |
| `NETWORK_POLICY` | `offline_only` | Reported on `/health` only |

---

## 8. Auth Model

- Bearer token: `Authorization: Bearer <token>` on API routes except `/health` and static `/app` assets.  
- Missing → **401**; wrong → **403**.  
- If `COGDEX_API_TOKEN` is empty, `serve` / app lifespan generates `secrets.token_urlsafe(32)`.  
- SPA: fragment → `localStorage`.  
- No users, roles, or scopes. Localhost bind only.

---

## 9. Sync & Notifications

- **`cogdex sync`:** Watchdog on `SYNC_DIR` enqueues paths into `sync_jobs`; a worker polls and ingests.  
- **API:** `GET /sync/jobs` exposes queue rows. The SPA “sync” summary is document counts, not a live watcher.  
- **Reminders:** `reminders` table + `notify/ticker.py` (`osascript`) exist, but nothing schedules general reminders yet. Document expiry notifications run while `serve` is up, or from a LaunchAgent (`cogdex notify --install`).

---

## 10. Out of Scope / Not Yet Implemented

| Item | Status |
|------|--------|
| Token streaming on `/ask` | Ollama called with `stream: False`; SPA waits for full JSON |
| Automatic fact extraction from chat | Facts are manual (CLI / API / UI) |
| General reminders (`reminders` table) | Schema + helpers only; document expiry notifications work |
| Hard `network_policy` enforcement | Flag only on `/health` |
| Pluggable vector backend | `VectorStore` ABC unused |
| TD1 / TD2 MRZ | TD3 passport only |
| OCR fallback for scanned `.doc` | `textutil` text layer only |

---

## 11. Packaging Intent (product)

This repository remains the **core + CLI + HTTP API + browser SPA**, plus a Tauri desktop shell.

| Surface | Role |
|---------|------|
| Library / agent | Indexing, memory, RAG |
| CLI | First-class power-user / scripting product |
| HTTP API | Integration boundary for GUI clients |
| Browser SPA (`/app/`) | Dev / interim UI |
| Desktop (`desktop/`) | Tauri 2 + React; starts or attaches to `cogdex serve` |

```
desktop/
├── design/       # Stitch reference (not shipped)
├── src/          # React UI
└── src-tauri/    # Rust shell + ensure_backend
```

Do not fork the brain into a separate GUI repo. Clients share libraries (CLI) or the localhost API (desktop).
