from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    max_tokens: int = Field(default=512, ge=1, le=4096)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    history: list[ChatMessage] = Field(
        default_factory=list,
        description="Prior turns in this thread so follow-ups keep context",
    )
    save: bool = Field(
        default=False,
        description="Append this question and answer to the saved chat thread",
    )


class SourceChunk(BaseModel):
    content: str
    source_path: str | None = None
    chunk_index: int | None = None
    distance: float | None = None


class SavedMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    citations: list[str] = Field(default_factory=list)
    sources: list[SourceChunk] = Field(default_factory=list)


class ChatResponse(BaseModel):
    messages: list[SavedMessage]
    chat_id: int | None = None


class ChatSummary(BaseModel):
    id: int
    title: str
    updated_at: str
    preview: str = ""
    active: bool = False


class ChatListResponse(BaseModel):
    chats: list[ChatSummary]
    active_id: int | None = None


class ProfileResponse(BaseModel):
    photo: str | None = None


class ProfileUpdate(BaseModel):
    photo: str = Field(..., min_length=1, description="data:image/... URL")


class ExpiryAlert(BaseModel):
    path: str
    name: str
    kind: str
    expires_on: str
    days_left: int
    status: Literal["expired", "soon", "ok"]
    note: str | None = None


class AlertsResponse(BaseModel):
    alerts: list[ExpiryAlert]
    attention: int = Field(description="How many are expired or expire within six months")


class DueNotice(BaseModel):
    path: str
    milestone: int
    title: str
    body: str


class DueNoticesResponse(BaseModel):
    notices: list[DueNotice]


class AskResponse(BaseModel):
    question: str
    answer: str
    citations: list[str] = Field(
        default_factory=list,
        description="File names whose text supports the answer, derived from the answer itself",
    )
    sources: list[SourceChunk]
    chat_id: int | None = Field(
        default=None, description="Saved chat this belongs to, when asked with save"
    )


class IngestRequest(BaseModel):
    path: str = Field(..., min_length=1, description="Absolute path to a file or directory")


class ReviewField(BaseModel):
    predicate: str = Field(..., min_length=1)
    object: str = Field(..., min_length=1)


class ReviewModel(BaseModel):
    id: int
    path: str
    name: str
    kind: str
    kind_label: str
    subject: str
    status: str
    fields: list[ReviewField]
    created_at: str


class ReviewsResponse(BaseModel):
    reviews: list[ReviewModel]


class ConfirmReviewRequest(BaseModel):
    subject: str = Field(..., min_length=1)
    fields: list[ReviewField] = Field(default_factory=list)


class IngestResponse(BaseModel):
    path: str
    chunks_indexed: int
    reviews: list[ReviewModel] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)  # names of files that could not be read


class RememberRequest(BaseModel):
    subject: str = Field(..., min_length=1)
    predicate: str = Field(..., min_length=1)
    object: str = Field(..., min_length=1)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class FactModel(BaseModel):
    id: int
    subject: str
    predicate: str
    object: str
    confidence: float
    created_at: str


class FactsResponse(BaseModel):
    facts: list[FactModel]


class DeleteResponse(BaseModel):
    deleted: int


class SyncJob(BaseModel):
    id: int
    path: str
    status: str
    attempts: int
    last_error: str | None = None
    updated_at: str


class SyncJobsResponse(BaseModel):
    jobs: list[SyncJob]


class DocumentModel(BaseModel):
    path: str
    name: str
    chunks: int
    indexed_at: str


class PreviewRequest(BaseModel):
    path: str


class PreviewPageRequest(PreviewRequest):
    page: int = 1


class PreviewResponse(BaseModel):
    kind: str
    pages: int = 0
    text: str = ""


class DocumentsResponse(BaseModel):
    documents: list[DocumentModel]
    total_chunks: int


class ModelStatus(BaseModel):
    role: str
    name: str
    present: bool


class DownloadProgress(BaseModel):
    step: str
    received: int
    total: int
    idle_seconds: int


class SetupStatus(BaseModel):
    download: DownloadProgress | None = None
    ollama_url: str
    ollama_reachable: bool
    ollama_error: str | None = None
    models: list[ModelStatus]
    db_path: str
    sync_dir: str
    sync_dir_missing: bool = False
    sync_paused: bool = False
    embedding_dim: int
    documents: int
    chunks: int
    facts: int
    pending_reviews: int = 0
    engine_installed: bool = True
    engine_ready: bool = False
    user_message: str = ""
    install_url: str | None = None


class PrepareResponse(BaseModel):
    ready: bool
    engine_installed: bool
    engine_running: bool
    models_ready: bool
    pulled: list[str] = Field(default_factory=list)
    install_url: str | None = None
    message: str


class SyncEvent(BaseModel):
    id: int
    kind: str  # added | updated | removed | skipped
    path: str
    name: str
    facts_removed: int = 0
    created_at: str
    # Why the file was not read, on "skipped" events.
    reason: str | None = None


class SyncEventsResponse(BaseModel):
    events: list[SyncEvent]
    latest_id: int
    pending: int = Field(0, description="Files the watcher has queued but not read yet")
    # Files in the watched folder that could not be read.
    skipped: int = 0


class SkippedFile(BaseModel):
    path: str
    name: str
    reason: str
    created_at: str


class SkippedFilesResponse(BaseModel):
    files: list[SkippedFile]


class SyncFolderRequest(BaseModel):
    path: str = Field(description="Folder Cogdex should watch and keep indexed")


class SyncFolderResponse(BaseModel):
    sync_dir: str


class ReindexRequest(BaseModel):
    path: str | None = Field(
        default=None,
        description="File or directory to re-ingest; defaults to the sync folder",
    )


class ReindexResponse(BaseModel):
    path: str
    documents_cleared: int
    chunks_indexed: int


class ExportRequest(BaseModel):
    path: str = Field(description="Where to write the memory CSV")


class ExportResponse(BaseModel):
    path: str
    facts: int
