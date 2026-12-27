# Cogdex

*Index your mind. Offline.*

Local-first personal AI agent with dual-memory indexing (semantic RAG + episodic facts).

Everything runs on your machine. Documents are chunked and embedded into SQLite,
chat runs against a local Ollama model, and no text, embedding, or query is sent
to a cloud API.

- **Semantic memory** — files you ingest (text, Markdown, PDF, Word, RTF, images)
become searchable chunks. Scanned PDFs and photos go through Apple Vision OCR.
- **Episodic memory** — short structured facts you store explicitly, injected
into every chat prompt.

This repository is the backend and the macOS desktop app. Testers install a
single `.dmg`; developers can also run the CLI and HTTP API below.

Licensed under the Apache License 2.0. See [LICENSE](LICENSE).

---



## 1. Prerequisites


| Requirement                      | Why                                    | Install                                           |
| -------------------------------- | -------------------------------------- | ------------------------------------------------- |
| macOS                            | Apple Vision OCR, native notifications | —                                                 |
| [uv](https://docs.astral.sh/uv/) | Python and dependency management       | `curl -LsSf https://astral.sh/uv/install.sh | sh` |
| [Ollama](https://ollama.com/)    | Local chat + embedding models          | `brew install ollama`                             |




## 2. Install

```bash
cd /Users/you/PycharmProjects/cogdex
uv sync
```

`uv sync` creates `.venv` and installs everything. It also provides a Python
build that can load SQLite extensions, which `sqlite-vec` requires.

## 3. Start Ollama and pull models

Ollama must be running before any ingest or chat command.

```bash
ollama serve                    # leave running in its own terminal
ollama pull qwen3.5:2b-q4_K_M   # chat model (~1.9 GB)
ollama pull embeddinggemma-2:270m  # embedding model, 768-dim (~378 MB)
```

Verify both are present:

```bash
ollama list
```

Then confirm Cogdex agrees with your setup:

```bash
uv run cogdex setup
```

```
           Cogdex Setup (Ollama)
┏━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Metric          ┃ Value                  ┃
┡━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━┩
│ Ollama URL      │ http://127.0.0.1:11434 │
│ Chat model      │ qwen3.5:2b-q4_K_M      │
│ Embedding model │ embeddinggemma-2:270m  │
│ Embedding dim   │ 768                    │
└─────────────────┴────────────────────────┘
```



## 4. Index your first document

```bash
uv run cogdex ingest ~/Documents/notes.md
```

```
Indexed 4 chunks from /Users/you/Documents/notes.md
```

Ingest a whole folder — subdirectories are walked and unsupported files skipped:

```bash
uv run cogdex ingest ~/Documents/Cogdex_Sync
```

Supported types:

| Kind          | Extensions                                          | How it is read                    |
| ------------- | --------------------------------------------------- | --------------------------------- |
| Plain text    | `.txt`, `.md`, `.markdown`                            | Read directly as UTF-8            |
| PDF           | `.pdf`                                                | Text layer, else Apple Vision OCR |
| Images        | `.png`, `.jpg`, `.jpeg`, `.webp`, `.tif`, `.tiff`      | Apple Vision OCR                  |
| Word and docs | `.doc`, `.docx`, `.rtf`, `.odt`                        | macOS `textutil`                  |

Word, RTF, and OpenDocument files go through `/usr/bin/textutil`, which ships with
macOS, so they cost no extra dependency. This covers legacy `.doc` too — the Word 97
binary format that has no usable pure-Python reader.

Note that `textutil` only extracts an existing text layer. A `.doc` that is really a
wrapper around scanned page images will come back empty rather than falling through
to OCR; export those pages as PDF or images instead.

Re-running on an unchanged file is a no-op:

```
Already indexed (unchanged): /Users/you/Documents/notes.md
```

**Scanned documents.** If a PDF has no text layer, Cogdex rasterizes each page at
300 DPI and runs Apple Vision OCR. If OCR still finds nothing, you get an explicit
error rather than a silent zero:

```
No extractable text in scan.pdf. Scans and photos need text legible enough for
OCR; Word, RTF, and ODT files must carry a real text layer.
```

OCR is imperfect on stylized documents. If a field comes out garbled, ingest a
clearer image of the same page, or store the correct value as a fact (step 6).

### Rebuilding the index

Ingest is incremental and never removes anything, so deleted or renamed files linger
in the index. To rebuild from scratch:

```bash
uv run cogdex reindex              # clears the index, re-reads the sync folder
uv run cogdex reindex ~/Documents  # rebuild from somewhere else instead
uv run cogdex reindex --yes        # skip the confirmation prompt
```

```
Cleared 9 document(s). Re-reading /Users/you/Documents/Cogdex_Sync …
Indexed 36 chunks from /Users/you/Documents/Cogdex_Sync
```

Two things to know. Your stored facts survive — only `documents` and `chunks` are
cleared. And the rebuild is scoped to the path you give it, so anything previously
ingested from outside that folder disappears from the index; re-add it with
`cogdex ingest`.

The clear and the re-ingest run in one transaction. If Ollama dies halfway through,
the whole thing rolls back and your old index is still there rather than half-built.

Reach for `reindex` after changing `COGDEX_CHUNK_SIZE`, swapping embedding models, or
improving OCR handling — anything where the existing chunks were built by older code.
Switching `COGDEX_EMBEDDING_MODEL` to one with a different dimension wipes the index
automatically on next open, since the vector table is dimension-specific.

### Clearing the database

`reset` empties the database without re-ingesting anything:

```bash
uv run cogdex reset          # everything: documents, chunks, facts, reminders, sync jobs
uv run cogdex reset --index  # only documents and chunks, keeping facts
uv run cogdex reset --yes    # skip the confirmation prompt
```

It shows what it is about to destroy and makes you confirm, defaulting to no:

```
  Will be deleted
┏━━━━━━━━━━━┳━━━━━━┓
┃ Table     ┃ Rows ┃
┡━━━━━━━━━━━╇━━━━━━┩
│ chunks    │   36 │
│ documents │    8 │
│ facts     │    3 │
│ reminders │    0 │
│ sync_jobs │    0 │
└───────────┴──────┘
Permanently delete 47 row(s)? [y/n] (n):
```

The schema and your recorded embedding dimension survive, so the database stays
usable — `cogdex reindex` afterwards rebuilds from the sync folder. A `VACUUM` runs
at the end, so the file on disk actually shrinks instead of staying at its old size.

Deleting the files by hand does the same job more bluntly, and is the only option if
the database is corrupt enough that the CLI cannot open it:

```bash
rm -f ~/Library/Application\ Support/Cogdex/cogdex.db*
```

The trailing `*` matters. WAL mode keeps `cogdex.db-wal` and `cogdex.db-shm` beside the
main file, and removing only `cogdex.db` can bring stale rows back from the leftover
WAL. Either way, stop any running `chat`, `sync`, or `serve` first.

## 5. Chat

```bash
uv run cogdex chat
```

```
Cogdex — local chat via Ollama (Ctrl+C to exit)

You: whats Kevin's passport number

Cogdex: Kevin's passport number is N1234567.
Source: Kevin_Passport.pdf
```

The source line is computed from the answer, not written by the model. Identifiers
in the reply are matched back against the retrieved text to find which file actually
contains them, so a small model cannot mislabel it. Nothing is cited when the
answer isn't in your documents; Cogdex replies "I couldn't find that in your
indexed documents."

### Passports and the machine-readable zone

OCR reads a passport bio-data page badly, because the Hindi and English labels sit in
two interleaved columns and come out shuffled:

```
41le ./ Passport No.
IND
84414 / Surname
N 1234567
```

The label lands next to the country code and the real number appears under "Surname",
which is enough to make a small model answer with nonsense. So Cogdex does not ask it
to untangle that. The MRZ across the foot of the page is printed in OCR-B to be
machine-read and every field carries a check digit, so it is decoded at ingest time
and prepended to the page:

```
PASSPORT DETAILS (decoded from the machine-readable zone, check digits verified):
Full name: KEVIN MARLOW
Passport number: N1234567
Nationality: IND
Sex: F
Date of birth: 1992-03-18
Date of expiry: 2031-06-11
```

Dates come out in ISO form, so the DD/MM versus MM/DD ambiguity never arises for
passports. A field whose check digit fails is dropped rather than guessed, and if the
passport number itself fails nothing is emitted at all. Only TD3 (the two-line, 
44-character passport layout) is decoded; ID-card layouts TD1 and TD2 are not.

The agent retrieves the top matching chunks, prepends any stored facts, and
instructs the model to answer only from that context. Temperature defaults to
`0.0` so it quotes rather than paraphrases. If the answer is not in your
documents, it should say so instead of guessing.

### Questions about dates

Ask for an age or whether something has expired and you get a real answer:

```
You: how old is Dylan?

Cogdex: Dylan is 40 years old. [Source: Dylan_Passport.pdf]

You: has Dylan's passport expired?

Cogdex: No, Dylan's passport has not expired. Source: Dylan_Passport.pdf
```

Small local models are bad at date arithmetic — they subtract years to get an age
even when the birthday has not happened yet, and they call a future expiry date
"expired". So Cogdex does not let the model do the maths. Every date in the
retrieved text is parsed in Python, measured against today, and handed over
pre-calculated:

```
DATE REFERENCE (already calculated for you, do not do date maths yourself):
- "05/09/1985" = 05 September 1985 (40 years 10 months ago, so a person born then is 40 years old); if that document writes dates month-first it is instead 09 May 1985 (41 years 2 months ago, so a person born then is 41 years old)
- "19/05/2027" = 19 May 2027 (9 months from now, so it has not passed yet)
```

`DD/MM/YYYY`, `MM/DD/YYYY`, `YYYY-MM-DD`, `15 JAN 2024`, and `March 4, 2001` are
all recognised. Purely numeric dates are read day-first, and when the month-first
reading is also a valid date both are shown so the model can pick using the rest
of the document — useful when Indian and US paperwork sit in the same index.

## 6. Store facts (episodic memory)

Facts are `subject predicate object` triples included in every chat prompt.
Useful for values you want remembered exactly, independent of any document.

```bash
uv run cogdex remember Dylan place_of_issue Houston
uv run cogdex remember Dylan first_name Dylan Walter   # spaces are fine
```

```
Stored fact #1: Dylan place_of_issue Houston
```

List, filter, and delete:

```bash
uv run cogdex facts
uv run cogdex facts --subject Dylan
uv run cogdex facts --predicate place_of_issue
uv run cogdex forget 1        # delete one by id
uv run cogdex forget --all    # clear all
```



## 7. Watch a folder

```bash
uv run cogdex sync
```

Watches `~/Documents/Cogdex_Sync`. New or modified files are queued in
`sync_jobs` and indexed in the background. Failures are recorded per file with
`status = 'error'` and a message, so one bad file never stalls the queue.

Check the queue at any time:

```bash
uv run cogdex db sync_jobs
```

---



## Inspecting the database

Everything lives in one SQLite file:

```
~/Library/Application Support/Cogdex/cogdex.db
```



### Built-in table view (recommended)

```bash
uv run cogdex db                      # list tables with row counts
uv run cogdex db facts                # show rows
uv run cogdex db documents --limit 5
uv run cogdex db chunks --limit 3     # embeddings shown as <3072 bytes>
```

```
Database: /Users/you/Library/Application Support/Cogdex/cogdex.db

       Tables
┏━━━━━━━━━━━┳━━━━━━┓
┃ Table     ┃ Rows ┃
┡━━━━━━━━━━━╇━━━━━━┩
│ chunks    │    5 │
│ documents │    3 │
│ facts     │    2 │
│ reminders │    0 │
│ settings  │    1 │
│ sync_jobs │    0 │
└───────────┴──────┘
```

This is the only viewer that opens every table, because it loads the
`sqlite-vec` extension for you.

### The sqlite-vec caveat for GUI tools

`chunks` is a `vec0` virtual table. Any tool that opens the database **without**
loading the `sqlite-vec` extension will fail on it with:

```
no such module: vec0
```

The ordinary tables (`facts`, `documents`, `sync_jobs`, `reminders`, `settings`)
open fine anywhere. Only `chunks` needs the extension.

### GUI options


| Tool                                                | Install                                     | Notes                                                           |
| --------------------------------------------------- | ------------------------------------------- | --------------------------------------------------------------- |
| [TablePlus](https://tableplus.com/)                 | `brew install --cask tableplus`             | Nicest UI; open the `.db` file directly                         |
| [DB Browser for SQLite](https://sqlitebrowser.org/) | `brew install --cask db-browser-for-sqlite` | Free; can load extensions under Edit → Preferences → Extensions |
| [DBeaver](https://dbeaver.io/)                      | `brew install --cask dbeaver-community`     | Heavier, cross-database                                         |


Point any of them at `~/Library/Application Support/Cogdex/cogdex.db`.
Copy the path with:

```bash
uv run cogdex db | head -1
```

Read-only browsing is safe while Cogdex runs, since the database uses WAL mode.
Avoid editing rows by hand in a GUI while the sync worker or API is running.

### Plain sqlite3 shell

```bash
sqlite3 ~/Library/Application\ Support/Cogdex/cogdex.db
```

```sql
.mode table
.headers on
SELECT subject, predicate, object FROM facts;
SELECT path, indexed_at FROM documents ORDER BY indexed_at DESC;
```

To reach `chunks` from the shell you must load the extension first:

```bash
uv run python -c "import sqlite_vec; print(sqlite_vec.loadable_path())"
```

```sql
.load /path/from/the/command/above
SELECT rowid, source_path, chunk_index FROM chunks LIMIT 5;
```



### Schema


| Table       | Contents                                                            |
| ----------- | ------------------------------------------------------------------- |
| `chunks`    | `vec0` virtual table: embeddings plus chunk text and source path    |
| `documents` | One row per ingested file with a content hash for change detection  |
| `facts`     | Episodic triples: subject, predicate, object, confidence            |
| `sync_jobs` | Watcher queue: `pending`, `processing`, `done`, `error`             |
| `reminders` | Scheduled notifications: `pending`, `fired`, `dismissed`, `snoozed` |
| `settings`  | Internal key/value, including the embedding dimension in use        |


---



## Browser app

A single-page app ships with the server for trying everything without the CLI.
Start the server and open the URL it prints:

```bash
uv run cogdex serve
```

```
Cogdex UI   http://127.0.0.1:8742/app/#token=<token>
API docs    http://127.0.0.1:8742/docs
Token       <token>
```

The token travels in the URL fragment, which browsers never send to a server, so
the page receives it without the API exposing it anywhere. It is saved to
`localStorage`, so afterwards plain `http://127.0.0.1:8742/` works — that redirects
to the app. If the token ever changes, the page asks you to paste the new one.

Three views:

- **Chat** — ask questions and get answers with the same retrieval the CLI uses.
  Follow-ups in the same thread keep prior turns (so “change the tone” still sees
  the draft). Use the **+** button for a new chat. The file chip under each answer
  is the computed citation; click it to read the exact retrieved text.
- **Memory & Index** — a table of indexed documents with their chunk counts and
  timestamps, plus buttons to ingest a path, rebuild, or clear the index. The
  **Memory** tab is About / Label / Value (e.g. Dylan · blood type · O+);
  under the hood those still map to subject / predicate / object.
- **Setup** — whether Ollama is reachable, whether each configured model is pulled,
  and the resolved database and sync paths.

There is no build step. The app is plain HTML, CSS, and JavaScript in
`src/cogdex/web/`, served by FastAPI on the same origin, so there is no CORS
configuration and nothing to install.

---



## HTTP API

The API is the integration boundary for the future desktop app; the CLI and the
browser app are both thin clients over the same code. Every request needs
`Authorization: Bearer <token>` except `/health` and the static app itself.

Set `COGDEX_API_TOKEN` yourself, or use the one `cogdex serve` prints.

```bash
COGDEX_API_TOKEN=secret uv run cogdex serve          # 127.0.0.1:8742
COGDEX_API_TOKEN=secret uv run cogdex serve --port 9000
```

Interactive docs at `http://127.0.0.1:8742/docs`. Click **Authorize**, paste your
token, and call any endpoint from the browser.


| Method   | Path             | Purpose                                       |
| -------- | ---------------- | --------------------------------------------- |
| `GET`    | `/health`        | Liveness; no auth                             |
| `POST`   | `/ask`           | RAG answer with citations and sources         |
| `POST`   | `/ingest`        | Index a file or directory                     |
| `GET`    | `/documents`     | Indexed documents with chunk counts           |
| `POST`   | `/reindex`       | Clear the index and re-ingest                 |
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

---



## Configuration

All settings are environment variables with a `COGDEX_` prefix, or a `.env` file
in the project root.


| Variable                  | Default                                | Notes                                   |
| ------------------------- | -------------------------------------- | --------------------------------------- |
| `COGDEX_DATA_DIR`         | `~/Library/Application Support/Cogdex` | Database and models live here           |
| `COGDEX_SYNC_DIR`         | `~/Documents/Cogdex_Sync`              | Folder watched by `cogdex sync`         |
| `COGDEX_API_TOKEN`        | generated and printed at startup       | Bearer token for the API                |
| `COGDEX_OLLAMA_BASE_URL`  | `http://127.0.0.1:11434`               |                                         |
| `COGDEX_CHAT_MODEL`       | `qwen3.5:2b-q4_K_M`                    | Any model in `ollama list`              |
| `COGDEX_EMBEDDING_MODEL`  | `embeddinggemma-2:270m`                | Changing this clears the index          |
| `COGDEX_EMBEDDING_DIM`    | `768`                                  | Must match the embedding model          |
| `COGDEX_CHAT_TEMPERATURE` | `0.0`                                  | Raise only if you want creative answers |
| `COGDEX_RETRIEVAL_K`      | `3`                                    | Chunks retrieved per question           |
| `COGDEX_CHUNK_SIZE`       | `512`                                  | Characters per chunk                    |


**Changing the embedding model.** Cogdex records which embedding model built the
index. A different model name, a different vector size, or a change to the
task-prefix scheme clears the index so search never mixes incompatible vectors.
Re-ingest afterwards (or let Setup / the folder watcher do it):

```bash
export COGDEX_EMBEDDING_MODEL=nomic-embed-text
export COGDEX_EMBEDDING_DIM=768
ollama pull nomic-embed-text
uv run cogdex ingest ~/Documents/Cogdex_Sync
```

---



## Troubleshooting


| Symptom                                         | Cause and fix                                                                                                                                                                             |
| ----------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Cannot reach Ollama at http://127.0.0.1:11434` | Ollama is not running. Start `ollama serve`.                                                                                                                                              |
| `Ollama returned no embeddings for model '...'` | Model not pulled. Run `ollama pull embeddinggemma-2:270m`.                                                                                                                                |
| `Indexed 0 chunks` / `No extractable text`      | Scanned PDF or image with no readable text. Try a higher-quality scan.                                                                                                                    |
| `no such module: vec0` in a GUI tool            | That tool did not load `sqlite-vec`. Use `cogdex db` instead.                                                                                                                             |
| `database is locked`                            | Another Cogdex process holds a write transaction. Find it with `lsof ~/Library/Application\ Support/Cogdex/cogdex.db` and exit it. Reading while `chat`, `sync`, or `serve` runs is fine. |
| `404 Not Found` at `http://127.0.0.1:8742`      | Fixed: the root now redirects to `/docs`. Restart the server.                                                                                                                             |
| `401` / `403` from the API                      | Missing or wrong bearer token.                                                                                                                                                            |
| Chat invents a wrong value                      | Usually garbled OCR in the source. Check with `cogdex db chunks`, then correct it via `cogdex remember`.                                                                                  |
| An age is off by one year                       | The date was read day-first but the document is month-first. Store the unambiguous date with `cogdex remember "<name>" "date of birth" "1985-09-05"`.                                     |


---



## Development

```bash
uv run pytest                          # full suite
uv run pytest tests/test_api.py -v     # one file
uv run ruff check src tests            # lint
uv run ruff check src tests --fix
```

Tests mock Ollama, so they run without the daemon.

### Desktop app (dev)

```bash
cd desktop
npm install
npm run tauri:dev
```

Dev builds start the backend with `uv run cogdex serve` from this repo. The
bundled Python interpreter is only used in a production `.app`.

### Package a Mac beta build

Apple silicon only. The result is an unsigned `.dmg` (testers use System
Settings → Privacy & Security → Open Anyway).

```bash
cd desktop
npm run build:mac
```

That script:

1. Copies a standalone CPython 3.12 into `desktop/src-tauri/resources/python/`
   and installs the locked dependencies plus the `cogdex` wheel.
2. Ad-hoc signs every Mach-O file (Apple silicon refuses unsigned native code).
3. Smoke-tests `import cogdex` and `GET /health`.
4. Runs `tauri build --target aarch64-apple-darwin`.

Output:

- `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Cogdex_0.1.0_aarch64.dmg`
- `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/macos/Cogdex.app`

`desktop/src-tauri/resources/` is gitignored; rebuild it on each machine.

Publish the `.dmg` on a public GitHub Release of
[cogdex-ai/cogdex-ai.github.io](https://github.com/cogdex-ai/cogdex-ai.github.io).
Install instructions live at [cogdex.app/install.html](https://cogdex.app/install.html).

### Ship an update

Installed copies do **not** check for updates on their own. In **Setup → Check
for updates**, the app reads `https://cogdex.app/latest.json`. If a newer build
exists, a card shows the version and what changed (the note you pass to the
release script). Nothing downloads until the user clicks **Update**. Updates
must be signed with the updater key, which is separate from Apple signing:

- Private key: `~/.tauri/cogdex-updater.key`
- Its password: Keychain item `cogdex-updater-key`
  (`security find-generic-password -s cogdex-updater-key -w`)
- Public key: `plugins.updater.pubkey` in `desktop/src-tauri/tauri.conf.json`

Back up the key file and password together (a password manager is fine). If
they are lost, existing installs can never be updated again and testers must
reinstall by hand.

```bash
scripts/release_mac.sh 0.1.1 "Fixes reading HEIC photos"   # bump, build, sign, stage, upload
scripts/release_mac.sh --publish 0.1.1                     # after the release files download
```

The first command commits the version bump, tags it, builds into
`dist/release/v0.1.1/`, and uploads the DMG and `.app.tar.gz` with the `gh` CLI
if it is installed and signed in (otherwise it prints what to upload). The second
refuses to run until both files download from GitHub, then pushes `latest.json`
and the new install link to the site checkout (`~/PycharmProjects/cogdex-site`,
or `COGDEX_SITE_DIR`).

### Project layout

```
cogdex/
├── src/cogdex/
│   ├── cli.py              # chat, ingest, reindex, reset, remember, facts, forget, db, sync, setup, serve
│   ├── api.py              # FastAPI app bound to 127.0.0.1, also serves the web app
│   ├── web/                # Browser SPA: index.html, app.js, styles.css (no build step)
│   ├── api_models.py       # Request/response schemas
│   ├── agent.py            # Dual-memory RAG orchestrator
│   ├── config.py           # Settings via COGDEX_* env vars
│   ├── dates.py            # Parses dates in context, precomputes ages/expiry
│   ├── mrz.py              # Decodes passport machine-readable zones
│   ├── db/
│   │   ├── connection.py   # SQLite + sqlite-vec bootstrap, WAL, dim migration
│   │   └── schema.sql      # facts, reminders, sync_jobs, documents, settings
│   ├── memory/
│   │   ├── semantic.py     # Chunk, OCR, embed, search
│   │   ├── episodic.py     # Structured fact storage
│   │   └── vector_store.py # Interface for a future backend swap
│   ├── inference/
│   │   ├── engine.py       # Chat wrapper
│   │   └── ollama.py       # Ollama HTTP client (embed + chat)
│   ├── sync/worker.py      # Watchdog + ingest queue
│   ├── notify/ticker.py    # macOS notifications via osascript
│   └── setup/wizard.py     # Hardware profile + model hints
├── tests/
├── pyproject.toml
└── README.md
```



### Not yet implemented

- Token streaming on `/ask`; the browser app waits for the whole answer
- Automatic fact extraction from conversation (facts are manual today)
- The background reminder ticker (`reminders` is written but never fired)
- Enforcement of `network_policy`; it is currently reported, not applied
- A signed, notarized Mac build (the beta `.dmg` is ad-hoc signed)

## License

Apache License 2.0. See [LICENSE](LICENSE).

The Cogdex name and logo are trademarks. The license covers the source code.
It does not grant the right to ship a modified build as Cogdex.

