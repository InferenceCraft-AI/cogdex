import argparse
import logging
import os
import secrets
import sys

from rich.console import Console
from rich.prompt import Confirm, Prompt
from rich.table import Table

from cogdex.agent import Agent
from cogdex.config import get_settings
from cogdex.db.connection import Database, scrub
from cogdex.erase import clear_logs, forget_documents, forget_everything
from cogdex.inference.ollama import OllamaError
from cogdex.memory.episodic import EpisodicMemory, Fact
from cogdex.memory.semantic import SemanticMemory
from cogdex.setup.wizard import run_setup
from cogdex.sync.worker import current_sync_dir, reread_all, resume_sync, run_sync_worker

console = Console()


def _database(settings) -> Database:
    """Open the database using the caller's settings rather than re-reading config."""
    return Database(settings.resolved_db_path, embedding_dim=settings.embedding_dim)


def cmd_chat(_: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()

    with _database(settings) as conn:
        agent = Agent(conn, settings)
        history: list[dict[str, str]] = []
        console.print("[bold]Cogdex[/bold] — local chat via Ollama (Ctrl+C to exit)\n")
        while True:
            try:
                question = Prompt.ask("[cyan]You[/cyan]")
            except (EOFError, KeyboardInterrupt):
                console.print("\nBye.")
                break
            if not question.strip():
                continue
            try:
                result = agent.ask(question.strip(), history=history)
            except OllamaError as exc:
                console.print(str(exc), style="red")
                continue
            history.append({"role": "user", "content": question.strip()})
            history.append({"role": "assistant", "content": result["answer"]})
            console.print(f"\n[green]Cogdex[/green]: {result['answer']}")
            if result["citations"]:
                console.print(f"[dim]Source: {', '.join(result['citations'])}[/dim]")
            console.print()


def cmd_ingest(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    path = args.path

    with _database(settings) as conn:
        semantic = SemanticMemory(conn, settings)
        try:
            count = semantic.ingest_path(path)
        except (FileNotFoundError, ValueError, RuntimeError, OllamaError) as exc:
            console.print(str(exc), style="red")
            sys.exit(1)

        if count == 0:
            console.print(f"Already indexed (unchanged): {path}")
        else:
            console.print(f"Indexed {count} chunks from {path}")
        from cogdex.review import pending_under

        pending = pending_under(conn, path)
        if pending:
            console.print(
                f"{len(pending)} document(s) need confirmation. "
                "Review them in the app, or run: cogdex reviews"
            )


def cmd_reindex(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()

    # With a path, clearing and re-ingesting share one transaction: Database only
    # commits on a clean exit, so a failure part-way leaves the old index intact.
    # Without one, each file replaces its own earlier reading.
    with _database(settings) as conn:
        path = args.path or current_sync_dir(conn, settings)
        semantic = SemanticMemory(conn, settings)
        indexed = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]

        if not args.yes and not Confirm.ask(
            f"Drop {indexed} indexed document(s) and re-read {path}?",
            default=False,
        ):
            console.print("Cancelled. Nothing changed.")
            return

        console.print(f"Re-reading {path} …")
        try:
            if args.path:
                semantic.clear_index()
                count = semantic.ingest_path(path)
            else:
                resume_sync(conn)
                _, count = reread_all(conn, settings)
        except (FileNotFoundError, ValueError, RuntimeError, OllamaError) as exc:
            console.print(str(exc), style="red")
            console.print("Your documents are still indexed as before.", style="yellow")
            sys.exit(1)

    console.print(f"Indexed {count} chunks from {path}")


# `settings` is deliberately absent: it holds the embedding dimension the vector
# table was built with, and losing it would force a needless rebuild.
INDEX_TABLES = ("chunks", "documents", "reviews")
RESETTABLE_TABLES = (
    *INDEX_TABLES,
    "facts",
    "reminders",
    "sync_jobs",
    "chat_messages",
    "chats",
    "expiry_notices",
)


def cmd_reset(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    tables = INDEX_TABLES if args.index else RESETTABLE_TABLES

    with _database(settings) as conn:
        counts = {
            name: conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            for name in tables  # names come from a module constant, not user input
        }
        total = sum(counts.values())

        if total == 0:
            console.print("Nothing to clear; those tables are already empty.")
            return

        summary = Table(title="Will be deleted")
        summary.add_column("Table")
        summary.add_column("Rows", justify="right")
        for name, count in counts.items():
            summary.add_row(name, str(count))
        console.print(summary)

        if not args.yes and not Confirm.ask(
            f"Permanently delete {total} row(s)?", default=False
        ):
            console.print("Cancelled. Nothing changed.")
            return

        (forget_documents if args.index else forget_everything)(conn, settings)

    # Its own connection: VACUUM cannot run inside the transaction above.
    scrub(settings.resolved_db_path)
    if not args.index:
        clear_logs(settings)

    console.print(f"Cleared {total} row(s) from {len(tables)} table(s).")
    if not args.index:
        console.print("Facts are gone too.")
    console.print("The sync folder is not read again until you run: cogdex reindex")


def cmd_sync(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    with _database(settings) as conn:
        folder = current_sync_dir(conn, settings)
    console.print(f"Watching {folder} …")
    run_sync_worker(settings)


def cmd_setup(_: argparse.Namespace) -> None:
    run_setup()


def cmd_remember(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    obj = " ".join(args.object).strip()
    with _database(settings) as conn:
        fact_id = EpisodicMemory(conn).remember(
            Fact(args.subject, args.predicate, obj)
        )
    console.print(f"Stored fact #{fact_id}: {args.subject} {args.predicate} {obj}")


def cmd_facts(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    with _database(settings) as conn:
        rows = EpisodicMemory(conn).recall(
            subject=args.subject,
            predicate=args.predicate,
        )
    if not rows:
        console.print("No facts stored.")
        return
    for row in rows:
        console.print(
            f"#{row['id']}  {row['subject']} {row['predicate']} {row['object']}"
        )


def cmd_reviews(_: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    from cogdex.extract import KIND_LABELS
    from cogdex.review import backfill, list_reviews

    with _database(settings) as conn:
        backfill(conn, SemanticMemory(conn, settings).document_texts())
        pending = list_reviews(conn, status="pending")
    if not pending:
        console.print("Nothing waiting to be confirmed.")
        return
    for item in pending:
        kind = KIND_LABELS.get(item.kind, item.kind)
        console.print(f"#{item.id}  {item.name}  ({kind}, about {item.subject})")
        for field in item.fields:
            console.print(f"     {field.predicate}: {field.object}")


def cmd_confirm(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    from cogdex.review import confirm, get

    with _database(settings) as conn:
        review = get(conn, args.id)
        if review is None:
            console.print(f"Review #{args.id} not found.", style="red")
            sys.exit(1)
        try:
            saved = confirm(conn, args.id, review.subject, list(review.fields))
        except ValueError as exc:
            console.print(str(exc), style="red")
            sys.exit(1)
    console.print(f"Saved {len(saved)} fact(s) about {review.subject}.")


def cmd_dismiss(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    from cogdex.review import dismiss

    with _database(settings) as conn:
        if not dismiss(conn, args.id):
            console.print(f"Review #{args.id} not found.", style="red")
            sys.exit(1)
    console.print(f"Discarded review #{args.id}. Nothing saved to Memory.")


def cmd_notify(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    from cogdex.expiry import find_expiries
    from cogdex.notify.launchd import install_expiry_agent
    from cogdex.notify.ticker import notify_expiries

    if args.install:
        path = install_expiry_agent(settings)
        if path is None:
            console.print("Move Cogdex to Applications first, then try again.")
        else:
            console.print(f"Expiry alerts will fire even when Cogdex is closed ({path}).")
        return

    from datetime import datetime

    with _database(settings) as conn:
        expiries = find_expiries(SemanticMemory(conn, settings).document_texts())
        sent = notify_expiries(conn, expiries, datetime.now().astimezone().date())
    if sent:
        console.print(f"Sent {len(sent)} notification(s).")
    else:
        console.print("No expiry alerts due.")


def cmd_forget(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    with _database(settings) as conn:
        mem = EpisodicMemory(conn)
        if args.all:
            count = mem.clear()
            console.print(f"Cleared {count} fact(s).")
            return
        if args.id is None:
            console.print("Provide a fact id or --all.", style="red")
            sys.exit(1)
        if mem.forget(args.id):
            console.print(f"Deleted fact #{args.id}.")
        else:
            console.print(f"Fact #{args.id} not found.", style="red")
            sys.exit(1)


def _user_tables(conn) -> list[str]:
    """Real tables, minus SQLite internals and sqlite-vec shadow tables."""
    rows = conn.execute(
        "SELECT name, sql FROM sqlite_master "
        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    virtual = {row["name"] for row in rows if row["sql"] and "USING vec0" in row["sql"]}
    shadow_prefixes = tuple(f"{name}_" for name in virtual)
    return [
        row["name"]
        for row in rows
        if not (shadow_prefixes and row["name"].startswith(shadow_prefixes))
    ]


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    text = str(value).replace("\n", " ")
    return text if len(text) <= 60 else f"{text[:57]}..."


def cmd_db(args: argparse.Namespace) -> None:
    settings = get_settings()
    settings.ensure_dirs()

    with _database(settings) as conn:
        tables = _user_tables(conn)

        if not args.table:
            console.print(f"Database: [bold]{settings.resolved_db_path}[/bold]\n")
            overview = Table(title="Tables")
            overview.add_column("Table")
            overview.add_column("Rows", justify="right")
            for name in tables:
                count = conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                overview.add_row(name, str(count))
            console.print(overview)
            console.print("\nShow rows with: cogdex db <table> [--limit N]")
            return

        if args.table not in tables:
            console.print(f"Unknown table: {args.table}", style="red")
            console.print(f"Available: {', '.join(tables)}")
            sys.exit(1)

        rows = conn.execute(
            f'SELECT * FROM "{args.table}" LIMIT ?',  # name validated above
            (args.limit,),
        ).fetchall()

    if not rows:
        console.print(f"{args.table} is empty.")
        return

    # sqlite3.Row.keys() returns column names; it is not a dict.
    columns = rows[0].keys()
    view = Table(title=f"{args.table} (showing {len(rows)})")
    for column in columns:
        view.add_column(column, overflow="fold")
    for row in rows:
        view.add_row(*[_cell(value) for value in tuple(row)])
    console.print(view)


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    settings = get_settings()
    port = args.port or settings.api_port

    # Settle the token here rather than letting the app invent one at startup, so
    # the browser URL below can carry it. The app re-reads it from the environment.
    token = settings.api_token or secrets.token_urlsafe(32)
    os.environ["COGDEX_API_TOKEN"] = token
    # Desktop (and other local clients) attach by reading this file.
    settings.persist_api_token(token)

    # The desktop app sends this process's output to a log file a user may share,
    # so the token is only shown to someone running the server in a terminal.
    if sys.stdout.isatty():
        base = f"http://{settings.api_host}:{port}"
        # In the fragment, so it reaches the page without ever being sent to the server.
        console.print(f"Cogdex UI   [bold]{base}/app/#token={token}[/bold]")
        console.print(f"API docs    {base}/docs")
        console.print(f"Token       {token}")
        console.print(f"Token file  {settings.resolved_api_token_path}\n")

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # The desktop polls every few seconds; per-request lines would bury real errors.
    uvicorn.run(
        "cogdex.api:app", host=settings.api_host, port=port, reload=False, access_log=False
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cogdex", description="Local-first personal AI agent")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("chat", help="Interactive REPL").set_defaults(func=cmd_chat)
    sub.add_parser("setup", help="Hardware profile + model recommendation").set_defaults(func=cmd_setup)

    ingest = sub.add_parser("ingest", help="Index a file or directory")
    ingest.add_argument("path", type=lambda p: __import__("pathlib").Path(p))
    ingest.set_defaults(func=cmd_ingest)

    remember = sub.add_parser(
        "remember",
        help="Store an episodic fact",
        epilog='Example: cogdex remember Dylan first_name "Dylan Walter"',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    remember.add_argument("subject", help="Who/what the fact is about")
    remember.add_argument("predicate", help="Relation, e.g. first_name")
    remember.add_argument(
        "object",
        nargs="+",
        help="Value (spaces allowed), e.g. Dylan Walter",
    )
    remember.set_defaults(func=cmd_remember)

    facts = sub.add_parser("facts", help="List stored episodic facts")
    facts.add_argument("--subject", default=None)
    facts.add_argument("--predicate", default=None)
    facts.set_defaults(func=cmd_facts)

    forget = sub.add_parser("forget", help="Delete episodic fact(s)")
    forget.add_argument("id", nargs="?", type=int, help="Fact id from `cogdex facts`")
    forget.add_argument("--all", action="store_true", help="Delete all facts")
    forget.set_defaults(func=cmd_forget)

    db = sub.add_parser("db", help="Inspect the SQLite database as tables")
    db.add_argument("table", nargs="?", default=None, help="Table name; omit to list tables")
    db.add_argument("--limit", type=int, default=20, help="Max rows to show (default 20)")
    db.set_defaults(func=cmd_db)

    reindex = sub.add_parser(
        "reindex",
        help="Clear the document index and re-ingest from scratch (keeps facts)",
        epilog="Defaults to the sync folder. Stored facts are never touched.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    reindex.add_argument(
        "path",
        nargs="?",
        default=None,
        type=lambda p: __import__("pathlib").Path(p),
        help="File or directory to re-ingest (default: the sync folder)",
    )
    reindex.add_argument("--yes", "-y", action="store_true", help="Skip the confirmation")
    reindex.set_defaults(func=cmd_reindex)

    reset = sub.add_parser(
        "reset",
        help="Delete everything stored in the database",
        epilog="Clears documents, chunks, facts, reminders, sync jobs, and the saved chat.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    reset.add_argument(
        "--index",
        action="store_true",
        help="Only clear indexed documents and chunks, keeping facts",
    )
    reset.add_argument("--yes", "-y", action="store_true", help="Skip the confirmation")
    reset.set_defaults(func=cmd_reset)

    sub.add_parser("sync", help="Start filesystem sync worker").set_defaults(func=cmd_sync)

    sub.add_parser("reviews", help="List extracted fields waiting for confirmation").set_defaults(
        func=cmd_reviews
    )
    confirm_review = sub.add_parser("confirm", help="Save extracted fields as facts")
    confirm_review.add_argument("id", type=int, help="Review id from `cogdex reviews`")
    confirm_review.set_defaults(func=cmd_confirm)
    dismiss_review = sub.add_parser("dismiss", help="Discard extracted fields without saving")
    dismiss_review.add_argument("id", type=int, help="Review id from `cogdex reviews`")
    dismiss_review.set_defaults(func=cmd_dismiss)

    notify = sub.add_parser(
        "notify",
        help="Send due expiry notifications, or install the background checker",
    )
    notify.add_argument(
        "--install",
        action="store_true",
        help="Install a LaunchAgent so alerts fire when Cogdex is closed",
    )
    notify.set_defaults(func=cmd_notify)

    serve = sub.add_parser("serve", help="Run local FastAPI server")
    serve.add_argument("--port", type=int, default=None)
    serve.set_defaults(func=cmd_serve)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
