export type ViewId = "home" | "chat" | "documents" | "people" | "reminders" | "settings";

/** Everything the screens list, loaded together so they always agree. */
export type Library = {
  documents: DocumentRow[];
  facts: FactRow[];
  alerts: ExpiryAlert[];
  skipped: SkippedFile[];
};

export type ChatTurn = { role: "user" | "assistant"; content: string };

export type SourceChunk = {
  source_path: string;
  content: string;
  chunk_index?: number;
};

export type AskResponse = {
  answer: string;
  citations: string[];
  sources: SourceChunk[];
  chat_id?: number | null;
};

export type SavedMessage = {
  role: "user" | "assistant";
  content: string;
  citations: string[];
  sources: SourceChunk[];
};

export type ChatSummary = {
  id: number;
  title: string;
  updated_at: string;
  preview: string;
  active: boolean;
};

export type DueNotice = {
  path: string;
  milestone: number;
  title: string;
  body: string;
};

export type SkippedFile = {
  path: string;
  name: string;
  reason: string;
  created_at: string;
};

export type SyncEvent = {
  id: number;
  kind: "added" | "updated" | "removed" | "skipped";
  path: string;
  name: string;
  /** Saved Memory details forgotten along with a removed file. */
  facts_removed: number;
  /** Why the file could not be read, on "skipped". */
  reason?: string | null;
  created_at: string;
};

export type ExpiryAlert = {
  path: string;
  name: string;
  kind: string;
  expires_on: string;
  days_left: number;
  status: "expired" | "soon" | "ok";
  note?: string | null;
};

export type ReviewField = {
  predicate: string;
  object: string;
};

export type Review = {
  id: number;
  path: string;
  name: string;
  kind: string;
  kind_label: string;
  subject: string;
  status: string;
  fields: ReviewField[];
  created_at: string;
};

export type DocumentPreviewInfo = { kind: "pages" | "text"; pages: number; text: string };

export type DocumentRow = {
  name: string;
  path: string;
  chunks: number;
  indexed_at: string;
};

export type FactRow = {
  id: number;
  subject: string;
  predicate: string;
  object: string;
  created_at?: string;
};

export type ModelStatus = {
  role: "chat" | "embedding" | string;
  name: string;
  present: boolean;
};

export type DownloadProgress = {
  step: "engine" | "chat" | "embedding";
  received: number;
  total: number;
  idle_seconds: number;
};

export type SetupStatus = {
  download?: DownloadProgress | null;
  ollama_reachable: boolean;
  ollama_url: string;
  ollama_error?: string | null;
  models: ModelStatus[];
  documents: number;
  chunks: number;
  facts: number;
  pending_reviews?: number;
  embedding_dim: number;
  db_path: string;
  sync_dir: string;
  sync_dir_missing?: boolean;
  sync_paused?: boolean;
  engine_installed?: boolean;
  engine_ready?: boolean;
  user_message?: string;
  install_url?: string | null;
};

export type PrepareResponse = {
  ready: boolean;
  engine_installed: boolean;
  engine_running: boolean;
  models_ready: boolean;
  pulled: string[];
  install_url: string | null;
  message: string;
};

export type BackendInfo = {
  baseUrl: string;
  token: string | null;
  startedByApp: boolean;
  healthy: boolean;
  message: string;
};

export type ConnState = "pending" | "ok" | "bad";
