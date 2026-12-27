# Inspecting the database

Everything lives in one SQLite file:

```
~/Library/Application Support/Cogdex/cogdex.db
```

## Built-in table view (recommended)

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

## The sqlite-vec caveat for GUI tools

`chunks` is a `vec0` virtual table. Any tool that opens the database **without**
loading the `sqlite-vec` extension will fail on it with:

```
no such module: vec0
```

The ordinary tables (`facts`, `documents`, `sync_jobs`, `reminders`, `settings`)
open fine anywhere. Only `chunks` needs the extension.

## GUI options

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

## Plain sqlite3 shell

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

## Schema

| Table       | Contents                                                            |
| ----------- | ------------------------------------------------------------------- |
| `chunks`    | `vec0` virtual table: embeddings plus chunk text and source path    |
| `documents` | One row per ingested file with a content hash for change detection  |
| `facts`     | Episodic triples: subject, predicate, object, confidence            |
| `sync_jobs` | Watcher queue: `pending`, `processing`, `done`, `error`             |
| `reminders` | Scheduled notifications: `pending`, `fired`, `dismissed`, `snoozed` |
| `settings`  | Internal key/value, including the embedding dimension in use        |
