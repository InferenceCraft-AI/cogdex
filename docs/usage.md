# Using Cogdex

Commands run from the repository root. For installation, see the [README](../README.md).

## Index documents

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
| Images        | `.png`, `.jpg`, `.jpeg`, `.webp`, `.tif`, `.tiff`, `.heic`, `.heif` | Apple Vision OCR                  |
| Word and docs | `.doc`, `.docx`, `.rtf`, `.odt`                        | macOS `textutil`                  |
| Spreadsheets  | `.xlsx`, `.csv`, `.tsv`                               | One line per row, with column names |
| Slides        | `.pptx`                                               | Text, tables and speaker notes    |
| Emails, pages | `.eml`, `.html`, `.htm`                               | Text; email attachments are named, not read |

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
clearer image of the same page, or store the correct value as a [fact](#store-facts).

### Rebuilding the index

`ingest` is incremental and never removes anything. To read everything again:

```bash
uv run cogdex reindex              # reads every known document again
uv run cogdex reindex ~/Documents  # index only this folder instead
uv run cogdex reindex --yes        # skip the confirmation prompt
```

Without a path, each document replaces its own earlier reading. One that cannot be
read now (a damaged file, a disk that is not connected) keeps what was read before,
and if the sync folder is missing or empty nothing changes. Facts are kept.

With a path, the index is cleared first, so documents from anywhere else are dropped.
That runs in one transaction: if it fails, your old index is still there.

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
usable. The search tables are rebuilt and the file is compacted, so the deleted text is
no longer in it. A full reset also empties the logs, which can name files.

The files in your sync folder stay, and Cogdex stops reading the folder until you ask
for it: `cogdex reindex`, `cogdex sync`, or **Read my folder again** in the app.

Deleting the files by hand does the same job more bluntly, and is the only option if
the database is corrupt enough that the CLI cannot open it:

```bash
rm -f ~/Library/Application\ Support/Cogdex/cogdex.db*
```

The trailing `*` matters. WAL mode keeps `cogdex.db-wal` and `cogdex.db-shm` beside the
main file, and removing only `cogdex.db` can bring stale rows back from the leftover
WAL. Either way, stop any running `chat`, `sync`, or `serve` first.

## Chat

```bash
uv run cogdex chat
```

```
Cogdex — local chat via Ollama (Ctrl+C to exit)

You: whats Kevin's passport number

Cogdex: Kevin's passport number is N1234567.
Source: Kevin_Passport.pdf
```

The source line shows which file the answer came from. See [How it works](how-it-works.md).

## Store facts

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

### Confirm details found in documents

Cogdex pulls fields such as passport numbers and expiry dates out of recognised
documents. They are saved as facts only after you confirm them:

```bash
uv run cogdex reviews      # list fields waiting for confirmation
uv run cogdex confirm 1    # save them as facts
uv run cogdex dismiss 1    # discard them
```

## Watch a folder

```bash
uv run cogdex sync
```

Watches `~/Documents/Cogdex_Sync`. New or modified files are queued in
`sync_jobs` and indexed in the background. A file that cannot be read does not
stall the queue. Cogdex records why, announces it once, and lists it under
**Documents** in **Couldn’t read** until the file is fixed or
removed. That includes a PDF that needs a password, a damaged file, a file with
no readable text, and types such as Excel that it cannot open yet.

Renaming or moving a file inside the folder keeps the details saved from it. Deleting
a file removes them. If the whole folder goes missing or is unexpectedly empty,
Cogdex removes nothing and says so under **Documents**.

Check the queue at any time:

```bash
uv run cogdex db sync_jobs
```

## Expiry notifications

While the backend runs, Cogdex checks for documents that expire soon and sends a macOS
notification. To get them while Cogdex is closed, install the background
checker:

```bash
uv run cogdex notify --install
```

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
