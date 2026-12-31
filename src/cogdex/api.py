import csv
import logging
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from cogdex import preview
from cogdex.agent import Agent
from cogdex.api_models import (
    AlertsResponse,
    AskRequest,
    AskResponse,
    ChatListResponse,
    ChatResponse,
    ChatSummary,
    ConfirmReviewRequest,
    DeleteResponse,
    DocumentModel,
    DocumentsResponse,
    DueNoticesResponse,
    ExpiryAlert,
    ExportRequest,
    ExportResponse,
    FactsResponse,
    IngestRequest,
    IngestResponse,
    ModelStatus,
    PrepareResponse,
    PreviewPageRequest,
    PreviewRequest,
    PreviewResponse,
    ProfileResponse,
    ProfileUpdate,
    ReindexRequest,
    ReindexResponse,
    RememberRequest,
    ReviewField,
    ReviewModel,
    ReviewsResponse,
    SetupStatus,
    SkippedFile,
    SkippedFilesResponse,
    SourceChunk,
    SyncEvent,
    SyncEventsResponse,
    SyncFolderRequest,
    SyncFolderResponse,
    SyncJobsResponse,
)
from cogdex.config import get_settings
from cogdex.db.connection import Database, connect, scrub, scrub_if_pending
from cogdex.erase import clear_logs, forget_documents, forget_everything
from cogdex.expiry import find_expiries
from cogdex.extract import KIND_LABELS, ExtractedField
from cogdex.inference import progress
from cogdex.inference.ollama import OllamaClient, OllamaError
from cogdex.inference.runtime import (
    engine_installed,
    ensure_engine_running,
    ensure_models,
    friendly_engine_error,
    install_engine,
    port_taken,
    status_message,
    stop_engine,
)
from cogdex.keepalive import KeepAlive
from cogdex.memory.chat_log import ChatLog
from cogdex.memory.episodic import EpisodicMemory, Fact
from cogdex.memory.semantic import SemanticMemory
from cogdex.notify.launchd import install_expiry_agent
from cogdex.notify.ticker import claim_due_notices
from cogdex.review import (
    Review,
    backfill,
    confirm,
    dismiss,
    list_reviews,
    pending_under,
)
from cogdex.sync.worker import (
    FolderWatcher,
    SyncPaused,
    current_sync_dir,
    latest_event_id,
    recent_events,
    reread_all,
    resume_sync,
    save_sync_dir,
    skip_reason,
    skipped_files,
    sync_dir_missing,
    sync_paused,
)

settings = get_settings()
logger = logging.getLogger(__name__)
watcher: FolderWatcher | None = None


def _today():
    return datetime.now().astimezone().date()


def _review_model(review: Review) -> ReviewModel:
    return ReviewModel(
        id=review.id,
        path=review.path,
        name=review.name,
        kind=review.kind,
        kind_label=KIND_LABELS.get(review.kind, review.kind.replace("_", " ").title()),
        subject=review.subject,
        status=review.status,
        fields=[ReviewField(predicate=f.predicate, object=f.object) for f in review.fields],
        created_at=review.created_at,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    if not settings.api_token:
        settings.api_token = secrets.token_urlsafe(32)
        # The desktop sidecar reads this line to authenticate; without it no client can call.
        print(f"COGDEX_API_TOKEN={settings.api_token}", flush=True)
    # Always refresh the on-disk token so a desktop attach can authenticate.
    settings.persist_api_token(settings.api_token)

    with Database(settings.resolved_db_path, embedding_dim=settings.embedding_dim) as conn:
        sync_dir = current_sync_dir(conn, settings)
    try:
        scrub_if_pending(settings.resolved_db_path)
    except sqlite3.Error:
        logger.warning("Could not finish compacting the database; trying again next time")

    if settings.expiry_notifications:
        try:
            install_expiry_agent(settings)
        except Exception:
            logger.exception("Could not install the expiry LaunchAgent")

    global watcher
    if settings.watch_sync_dir:
        watcher = FolderWatcher(settings)
        try:
            watcher.start(sync_dir)
        except Exception:
            logger.exception("Could not start watching %s", sync_dir)

    yield
    if watcher is not None:
        watcher.stop()
        watcher = None
    stop_engine()


app = FastAPI(
    title="Cogdex API",
    description="Local-first personal AI agent",
    version="0.1.0",
    lifespan=lifespan,
)

# Added before CORS, so that a reply kept open still carries the CORS headers.
app.add_middleware(KeepAlive)

# Tauri (and Vite) load from a different origin than the API. Localhost-only
# clients with a bearer token; this does not open the API to the public internet.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=(
        r"https?://(localhost|127\.0\.0\.1)(:\d+)?"
        r"|tauri://localhost"
        r"|https://tauri\.localhost"
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_conn() -> Iterator[sqlite3.Connection]:
    """One SQLite connection per request; sync endpoints run on a threadpool."""
    conn = connect(settings.resolved_db_path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def verify_token(authorization: str | None = Header(default=None)) -> None:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    if token != settings.api_token:
        raise HTTPException(status_code=403, detail="Invalid token")


WEB_DIR = Path(__file__).parent / "web"
app.mount("/app", StaticFiles(directory=WEB_DIR, html=True), name="app")


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/app/")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "offline": settings.network_policy == "offline_only"}


@app.post("/ask", response_model=AskResponse, dependencies=[Depends(verify_token)])
def ask(request: AskRequest, conn: sqlite3.Connection = Depends(get_conn)) -> AskResponse:
    agent = Agent(conn, settings)
    log = ChatLog(conn)
    chat_id = None
    if request.save:
        # Settled now: by the time the answer is ready another chat may be open.
        chat_id = log.begin(request.question)
        conn.commit()
    try:
        result = agent.ask(
            request.question,
            max_tokens=request.max_tokens,
            temperature=request.temperature,
            history=[m.model_dump() for m in request.history],
        )
    except Exception as exc:
        if chat_id is not None:
            log.abandon(chat_id)
            conn.commit()
        if not isinstance(exc, OllamaError):
            raise
        raise HTTPException(status_code=503, detail=friendly_engine_error(exc)) from exc

    if chat_id is not None:
        log.append(
            request.question, result["answer"], result["citations"], result["sources"], chat_id
        )
        conn.commit()

    sources = [SourceChunk(**s) for s in result["sources"]]
    return AskResponse(
        question=result["question"],
        answer=result["answer"],
        citations=result["citations"],
        sources=sources,
        chat_id=chat_id,
    )


@app.get("/alerts", response_model=AlertsResponse, dependencies=[Depends(verify_token)])
def alerts(conn: sqlite3.Connection = Depends(get_conn)) -> AlertsResponse:
    today = _today()
    found = [
        ExpiryAlert(
            path=e.path,
            name=e.name,
            kind=e.kind,
            expires_on=e.expires_on.isoformat(),
            days_left=e.days_left(today),
            status=e.status(today),
            note=e.note(today),
        )
        for e in find_expiries(SemanticMemory(conn, settings).document_texts())
    ]
    return AlertsResponse(
        alerts=found, attention=sum(alert.status != "ok" for alert in found)
    )


@app.post("/notify/due", response_model=DueNoticesResponse, dependencies=[Depends(verify_token)])
def claim_due_notifications(conn: sqlite3.Connection = Depends(get_conn)) -> DueNoticesResponse:
    """Hand due expiry banners to the app. Does not call osascript."""
    notices = claim_due_notices(
        conn,
        find_expiries(SemanticMemory(conn, settings).document_texts()),
        _today(),
    )
    return DueNoticesResponse(notices=notices)


@app.get("/chat", response_model=ChatResponse, dependencies=[Depends(verify_token)])
def saved_chat(conn: sqlite3.Connection = Depends(get_conn)) -> ChatResponse:
    log = ChatLog(conn)
    return ChatResponse(messages=log.messages(), chat_id=log.active_id())


@app.delete("/chat", response_model=DeleteResponse, dependencies=[Depends(verify_token)])
def clear_chat(conn: sqlite3.Connection = Depends(get_conn)) -> DeleteResponse:
    return DeleteResponse(deleted=ChatLog(conn).clear())


@app.get("/chats", response_model=ChatListResponse, dependencies=[Depends(verify_token)])
def list_chats(conn: sqlite3.Connection = Depends(get_conn)) -> ChatListResponse:
    log = ChatLog(conn)
    return ChatListResponse(
        chats=[ChatSummary(**row) for row in log.summaries()],
        active_id=log.active_id(),
    )


@app.post("/chats", response_model=ChatResponse, dependencies=[Depends(verify_token)])
def new_chat(conn: sqlite3.Connection = Depends(get_conn)) -> ChatResponse:
    log = ChatLog(conn)
    chat_id = log.start_new()
    return ChatResponse(messages=log.messages(chat_id), chat_id=chat_id)


@app.post("/chats/{chat_id}/activate", response_model=ChatResponse, dependencies=[Depends(verify_token)])
def activate_chat(chat_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> ChatResponse:
    log = ChatLog(conn)
    try:
        log.activate(chat_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Chat not found") from exc
    return ChatResponse(messages=log.messages(chat_id), chat_id=chat_id)


@app.delete("/chats/{chat_id}", response_model=DeleteResponse, dependencies=[Depends(verify_token)])
def delete_saved_chat(chat_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> DeleteResponse:
    return DeleteResponse(deleted=ChatLog(conn).delete_chat(chat_id))


PROFILE_KEY = "profile_photo"
PROFILE_MAX = 350_000


@app.get("/profile", response_model=ProfileResponse, dependencies=[Depends(verify_token)])
def get_profile(conn: sqlite3.Connection = Depends(get_conn)) -> ProfileResponse:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (PROFILE_KEY,)).fetchone()
    return ProfileResponse(photo=row["value"] if row else None)


@app.put("/profile", response_model=ProfileResponse, dependencies=[Depends(verify_token)])
def put_profile(
    request: ProfileUpdate, conn: sqlite3.Connection = Depends(get_conn)
) -> ProfileResponse:
    photo = request.photo.strip()
    if not photo.startswith("data:image/"):
        raise HTTPException(status_code=422, detail="Choose a JPEG or PNG photo.")
    if len(photo) > PROFILE_MAX:
        raise HTTPException(status_code=422, detail="That photo is too large. Try a smaller one.")
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (PROFILE_KEY, photo),
    )
    return ProfileResponse(photo=photo)


@app.delete("/profile", response_model=DeleteResponse, dependencies=[Depends(verify_token)])
def clear_profile(conn: sqlite3.Connection = Depends(get_conn)) -> DeleteResponse:
    deleted = conn.execute("DELETE FROM settings WHERE key = ?", (PROFILE_KEY,)).rowcount
    return DeleteResponse(deleted=deleted)


@app.post("/ingest", response_model=IngestResponse, dependencies=[Depends(verify_token)])
def ingest(
    request: IngestRequest,
    conn: sqlite3.Connection = Depends(get_conn),
) -> IngestResponse:
    path = Path(request.path).expanduser()
    semantic = SemanticMemory(conn, settings)
    skipped: list[Path] = []
    try:
        count = semantic.ingest_path(path, skipped)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=friendly_engine_error(exc)) from exc
    except sqlite3.Error:
        raise
    except Exception as exc:
        logger.info("Could not read an added file: %s", type(exc).__name__)
        reason = skip_reason(path, exc)
        raise HTTPException(
            status_code=422, detail=f"{reason[0].upper()}{reason[1:]}."
        ) from exc

    return IngestResponse(
        path=str(path),
        chunks_indexed=count,
        skipped=[file.name for file in skipped],
        reviews=[_review_model(item) for item in pending_under(conn, path)],
    )


@app.get("/facts", response_model=FactsResponse, dependencies=[Depends(verify_token)])
def list_facts(
    subject: str | None = None,
    predicate: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> FactsResponse:
    rows = EpisodicMemory(conn).recall(subject=subject, predicate=predicate)
    return FactsResponse(facts=rows)


@app.post("/facts", response_model=FactsResponse, dependencies=[Depends(verify_token)])
def remember(
    request: RememberRequest,
    conn: sqlite3.Connection = Depends(get_conn),
) -> FactsResponse:
    memory = EpisodicMemory(conn)
    memory.remember(
        Fact(
            subject=request.subject,
            predicate=request.predicate,
            object=request.object,
            confidence=request.confidence,
        )
    )
    rows = memory.recall(subject=request.subject, predicate=request.predicate)
    return FactsResponse(facts=rows)


@app.delete("/facts/{fact_id}", response_model=DeleteResponse, dependencies=[Depends(verify_token)])
def forget(fact_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> DeleteResponse:
    if not EpisodicMemory(conn).forget(fact_id):
        raise HTTPException(status_code=404, detail=f"Fact {fact_id} not found")
    return DeleteResponse(deleted=1)


@app.delete("/facts", response_model=DeleteResponse, dependencies=[Depends(verify_token)])
def clear_facts(conn: sqlite3.Connection = Depends(get_conn)) -> DeleteResponse:
    return DeleteResponse(deleted=EpisodicMemory(conn).clear())


@app.get("/reviews", response_model=ReviewsResponse, dependencies=[Depends(verify_token)])
def reviews(
    status: str | None = "pending",
    conn: sqlite3.Connection = Depends(get_conn),
) -> ReviewsResponse:
    if status == "pending":
        backfill(conn, SemanticMemory(conn, settings).document_texts())
    return ReviewsResponse(reviews=[_review_model(item) for item in list_reviews(conn, status)])


@app.post(
    "/reviews/{review_id}/confirm",
    response_model=FactsResponse,
    dependencies=[Depends(verify_token)],
)
def confirm_review(
    review_id: int,
    request: ConfirmReviewRequest,
    conn: sqlite3.Connection = Depends(get_conn),
) -> FactsResponse:
    try:
        confirm(
            conn,
            review_id,
            request.subject,
            [ExtractedField(field.predicate, field.object) for field in request.fields],
        )
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Review {review_id} not found") from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    rows = EpisodicMemory(conn).recall(subject=request.subject.strip())
    return FactsResponse(facts=rows)


@app.post(
    "/reviews/{review_id}/dismiss",
    response_model=DeleteResponse,
    dependencies=[Depends(verify_token)],
)
def dismiss_review(
    review_id: int,
    conn: sqlite3.Connection = Depends(get_conn),
) -> DeleteResponse:
    if not dismiss(conn, review_id):
        raise HTTPException(status_code=404, detail=f"Review {review_id} not found")
    return DeleteResponse(deleted=1)


@app.get("/documents", response_model=DocumentsResponse, dependencies=[Depends(verify_token)])
def list_documents(conn: sqlite3.Connection = Depends(get_conn)) -> DocumentsResponse:
    rows = conn.execute(
        """
        SELECT d.path,
               d.indexed_at,
               (SELECT COUNT(*) FROM chunks WHERE source_path = d.path) AS chunks
        FROM documents d
        ORDER BY d.indexed_at DESC
        """
    ).fetchall()
    documents = [
        DocumentModel(
            path=row["path"],
            name=Path(row["path"]).name,
            chunks=row["chunks"],
            indexed_at=row["indexed_at"],
        )
        for row in rows
    ]
    return DocumentsResponse(
        documents=documents,
        total_chunks=sum(doc.chunks for doc in documents),
    )


def _indexed_path(conn: sqlite3.Connection, path: str) -> Path:
    """``path``, if it is a document in Cogdex. Nothing else on this Mac is shown."""
    if not conn.execute("SELECT 1 FROM documents WHERE path = ?", (path,)).fetchone():
        raise HTTPException(status_code=404, detail="This document is no longer in Cogdex.")
    return Path(path)


# POST, so that file names stay out of the request log.
@app.post(
    "/documents/preview", response_model=PreviewResponse, dependencies=[Depends(verify_token)]
)
def preview_document(
    request: PreviewRequest, conn: sqlite3.Connection = Depends(get_conn)
) -> PreviewResponse:
    path = _indexed_path(conn, request.path)
    try:
        found = preview.describe(path, SemanticMemory(conn, settings))
    except preview.PreviewError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return PreviewResponse(kind=found.kind, pages=found.pages, text=found.text)


@app.post("/documents/page", dependencies=[Depends(verify_token)])
def preview_page(
    request: PreviewPageRequest, conn: sqlite3.Connection = Depends(get_conn)
) -> Response:
    path = _indexed_path(conn, request.path)
    try:
        picture = preview.page_jpeg(path, request.page)
    except preview.PreviewError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(picture, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


def _model_present(wanted: str, available: list[str]) -> bool:
    return OllamaClient(settings).model_present(wanted, available)


@app.get("/setup/status", response_model=SetupStatus, dependencies=[Depends(verify_token)])
def setup_status(conn: sqlite3.Connection = Depends(get_conn)) -> SetupStatus:
    available: list[str] = []
    error: str | None = None
    try:
        available = OllamaClient(settings).list_models()
    except OllamaError as exc:
        error = str(exc)

    counts = {
        table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("documents", "chunks", "facts")
    }
    pending = conn.execute(
        "SELECT COUNT(*) FROM reviews WHERE status = 'pending'"
    ).fetchone()[0]

    models = [
        ModelStatus(role=role, name=name, present=_model_present(name, available))
        for role, name in (
            ("chat", settings.chat_model),
            ("embedding", settings.embedding_model),
        )
    ]
    reachable = error is None
    installed = engine_installed(settings)
    models_ready = reachable and all(model.present for model in models)
    return SetupStatus(
        ollama_url=settings.ollama_base_url,
        ollama_reachable=reachable,
        ollama_error=error,
        models=models,
        db_path=str(settings.resolved_db_path),
        sync_dir=str(current_sync_dir(conn, settings)),
        sync_dir_missing=sync_dir_missing(conn),
        sync_paused=sync_paused(conn),
        embedding_dim=settings.embedding_dim,
        documents=counts["documents"],
        chunks=counts["chunks"],
        facts=counts["facts"],
        pending_reviews=pending,
        engine_installed=installed,
        engine_ready=models_ready,
        user_message=status_message(
            installed=installed,
            reachable=reachable,
            models_ready=models_ready,
        ),
        install_url=None,
        download=progress.snapshot(),
    )


@app.post("/setup/prepare", response_model=PrepareResponse, dependencies=[Depends(verify_token)])
def setup_prepare() -> PrepareResponse:
    """Install the engine if needed, start it, and download missing models."""
    if not engine_installed(settings):
        try:
            install_engine(settings)
        except OllamaError as exc:
            raise HTTPException(status_code=503, detail=friendly_engine_error(exc, downloading=True)) from exc

    running = ensure_engine_running(settings)
    if not running:
        return PrepareResponse(
            ready=False,
            engine_installed=engine_installed(settings),
            engine_running=False,
            models_ready=False,
            message=(
                "Another app on this Mac is in the way of Cogdex’s assistant. "
                "Restart your Mac, then open Cogdex first."
                if port_taken(settings)
                else "Cogdex couldn’t start its assistant. Quit Cogdex and open it again."
            ),
        )

    try:
        pulled = ensure_models(settings)
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=friendly_engine_error(exc, downloading=True)) from exc

    return PrepareResponse(
        ready=True,
        engine_installed=True,
        engine_running=True,
        models_ready=True,
        pulled=pulled,
        message=status_message(installed=True, reachable=True, models_ready=True),
    )


@app.post("/reindex", response_model=ReindexResponse, dependencies=[Depends(verify_token)])
def reindex(
    request: ReindexRequest,
    conn: sqlite3.Connection = Depends(get_conn),
) -> ReindexResponse:
    if not request.path:
        before = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        resume_sync(conn)
        conn.commit()
        try:
            _, chunks = reread_all(conn, settings)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(
                status_code=422, detail="macOS did not allow Cogdex to open your folder."
            ) from exc
        except SyncPaused as exc:
            raise HTTPException(
                status_code=409, detail="Stopped, because your documents were deleted."
            ) from exc
        except OllamaError as exc:
            raise HTTPException(status_code=503, detail=friendly_engine_error(exc)) from exc
        return ReindexResponse(
            path=str(current_sync_dir(conn, settings)),
            documents_cleared=before,
            chunks_indexed=chunks,
        )

    path = Path(request.path).expanduser()
    semantic = SemanticMemory(conn, settings)

    # get_conn only commits on a clean return, so a failure here leaves the old
    # index in place rather than half-rebuilt.
    cleared = semantic.clear_index()
    try:
        count = semantic.ingest_path(path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=friendly_engine_error(exc)) from exc

    return ReindexResponse(path=str(path), documents_cleared=cleared, chunks_indexed=count)


@app.delete("/index", response_model=DeleteResponse, dependencies=[Depends(verify_token)])
def clear_index(conn: sqlite3.Connection = Depends(get_conn)) -> DeleteResponse:
    """Forget every document. The folder is not read again until someone asks."""
    removed = forget_documents(conn, settings)
    conn.commit()
    _scrub_database()
    return DeleteResponse(deleted=removed)


def _csv_cell(value: str) -> str:
    """Stop a spreadsheet treating a saved detail as a formula."""
    if value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


@app.post("/export/memory", response_model=ExportResponse, dependencies=[Depends(verify_token)])
def export_memory(
    request: ExportRequest, conn: sqlite3.Connection = Depends(get_conn)
) -> ExportResponse:
    """Write Memory to a CSV the person chose. Documents themselves are not copied."""
    dest = Path(request.path).expanduser()
    if dest.suffix.lower() != ".csv":
        raise HTTPException(status_code=422, detail="Choose a file ending in .csv.")
    if dest.is_dir():
        raise HTTPException(status_code=422, detail="Choose a file, not a folder.")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        rows = conn.execute(
            "SELECT subject, predicate, object, created_at FROM facts ORDER BY id"
        ).fetchall()
        with dest.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["who", "detail", "value", "saved_at"])
            for row in rows:
                writer.writerow(
                    [
                        _csv_cell(row["subject"]),
                        _csv_cell(row["predicate"]),
                        _csv_cell(row["object"]),
                        row["created_at"],
                    ]
                )
    except OSError as exc:
        raise HTTPException(status_code=422, detail="Couldn't save that file.") from exc
    return ExportResponse(path=str(dest), facts=len(rows))


@app.delete("/data", response_model=DeleteResponse, dependencies=[Depends(verify_token)])
def erase_personal_data(conn: sqlite3.Connection = Depends(get_conn)) -> DeleteResponse:
    """Remove documents, memory, chats, and the profile photo from this Mac.

    The downloaded engine stays, so setup does not have to run again.
    """
    from cogdex.notify.launchd import uninstall_expiry_agent

    removed = forget_everything(conn, settings)
    conn.commit()
    uninstall_expiry_agent()
    clear_logs(settings)
    _scrub_database()
    return DeleteResponse(deleted=removed)


def _scrub_database() -> None:
    try:
        scrub(settings.resolved_db_path)
    except sqlite3.Error as exc:
        logger.warning("Could not compact the database: %s", exc)
        raise HTTPException(
            status_code=503,
            detail=(
                "Cogdex deleted your information, but a copy may remain in its file. "
                "Quit Cogdex and open it again to finish."
            ),
        ) from exc


@app.put("/sync/folder", response_model=SyncFolderResponse, dependencies=[Depends(verify_token)])
def set_sync_folder(
    request: SyncFolderRequest,
    conn: sqlite3.Connection = Depends(get_conn),
) -> SyncFolderResponse:
    """Watch a different folder. Documents already indexed from the old one stay."""
    folder = Path(request.path).expanduser().resolve()
    if not folder.is_dir():
        raise HTTPException(status_code=404, detail=f"Folder not found: {folder}")
    if folder == Path(folder.anchor) or folder == Path.home():
        raise HTTPException(
            status_code=422,
            detail="Pick a folder for your documents, not your whole disk or home folder.",
        )
    save_sync_dir(conn, folder)
    resume_sync(conn)
    conn.commit()
    if watcher is not None:
        watcher.watch(folder)
    return SyncFolderResponse(sync_dir=str(folder))


@app.get("/sync/events", response_model=SyncEventsResponse, dependencies=[Depends(verify_token)])
def sync_events(
    after: int | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> SyncEventsResponse:
    """What the folder watcher changed since event ``after``.

    Without ``after`` only the current position is returned, so a client that has
    never polled starts from now instead of replaying old history.
    """
    rows = recent_events(conn, after) if after is not None else []
    return SyncEventsResponse(
        events=[SyncEvent(**row, name=Path(row["path"]).name) for row in rows],
        latest_id=max([row["id"] for row in rows], default=latest_event_id(conn)),
        pending=conn.execute(
            "SELECT COUNT(*) FROM sync_jobs WHERE status IN ('pending', 'processing')"
        ).fetchone()[0],
        skipped=conn.execute("SELECT COUNT(*) FROM skipped_files").fetchone()[0],
    )


@app.get(
    "/sync/skipped", response_model=SkippedFilesResponse, dependencies=[Depends(verify_token)]
)
def sync_skipped(conn: sqlite3.Connection = Depends(get_conn)) -> SkippedFilesResponse:
    """Files in the watched folder that could not be read, and why."""
    return SkippedFilesResponse(
        files=[SkippedFile(**row, name=Path(row["path"]).name) for row in skipped_files(conn)]
    )


@app.get("/sync/jobs", response_model=SyncJobsResponse, dependencies=[Depends(verify_token)])
def sync_jobs(
    status: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> SyncJobsResponse:
    where = "WHERE status = ?" if status else ""
    params = (status,) if status else ()
    rows = conn.execute(
        f"""
        SELECT id, path, status, attempts, last_error, updated_at
        FROM sync_jobs
        {where}
        ORDER BY updated_at DESC
        """,
        params,
    ).fetchall()
    return SyncJobsResponse(jobs=[dict(row) for row in rows])
