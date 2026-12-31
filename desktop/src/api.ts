import { invoke } from "@tauri-apps/api/core";
import { ApiError, onTime } from "./lateReply";
import type {
  AskResponse,
  BackendInfo,
  ChatSummary,
  ChatTurn,
  DocumentPreviewInfo,
  DocumentRow,
  DueNotice,
  ExpiryAlert,
  FactRow,
  PrepareResponse,
  Review,
  ReviewField,
  SavedMessage,
  SetupStatus,
  SkippedFile,
  SyncEvent,
} from "./types";

const TOKEN_KEY = "cogdex.token";
const BASE_KEY = "cogdex.baseUrl";

export { ApiError };

let baseUrl = localStorage.getItem(BASE_KEY) || "http://127.0.0.1:8742";
let token = localStorage.getItem(TOKEN_KEY) || "";

export function getToken() {
  return token;
}

export function setToken(next: string) {
  token = next.trim();
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function clearToken() {
  token = "";
  localStorage.removeItem(TOKEN_KEY);
}

export function getBaseUrl() {
  return baseUrl;
}

export function setBaseUrl(next: string) {
  baseUrl = next.replace(/\/$/, "");
  localStorage.setItem(BASE_KEY, baseUrl);
}

export async function ensureBackend(): Promise<BackendInfo> {
  const info = await invoke<BackendInfo>("ensure_backend");
  setBaseUrl(info.baseUrl);
  // Always prefer the token from Rust (env / token file / spawned serve).
  if (info.token) setToken(info.token);
  return info;
}

export async function fetchAppLocation(): Promise<{ needsMove: boolean }> {
  try {
    return await invoke<{ needsMove: boolean }>("app_location");
  } catch {
    return { needsMove: false };
  }
}

export function moveToApplications(): Promise<void> {
  return invoke("move_to_applications");
}

/** Removes the app and everything it saved, then quits. Only returns if that failed. */
export async function uninstallCogdex(): Promise<void> {
  try {
    await invoke("uninstall_cogdex");
  } catch (error) {
    throw new Error(typeof error === "string" ? error : "Couldn’t uninstall Cogdex. Try again.");
  }
}

export function copyDiagnostics(): Promise<void> {
  return invoke("copy_diagnostics");
}

/** Open a mailto: link with the system mail client (not the browser). */
export function openMailto(url: string): Promise<void> {
  return invoke("open_mailto", { url });
}

/** Re-read ~/Library/Application Support/Cogdex/api_token and apply it. */
export async function reloadTokenFromDisk(): Promise<string | null> {
  const next = await invoke<string | null>("read_api_token");
  if (next) setToken(next);
  return next;
}

type RequestOptions = { method?: string; body?: unknown; wait?: boolean };

async function request(
  path: string,
  { method = "GET", body, wait }: RequestOptions = {},
): Promise<Response> {
  const response = await fetch(`${baseUrl}${path}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      // The web view drops a request that hears nothing for 60 seconds.
      ...(wait ? { "X-Cogdex-Wait": "1" } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    // The web view's own words are "Load failed".
    throw new Error("Cogdex didn’t respond. Try again. If that doesn’t help, quit Cogdex and open it again.");
  });

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const payload = await response.json();
      if (payload.detail) detail = String(payload.detail);
    } catch {
      /* ignore */
    }
    throw new ApiError(detail, response.status);
  }
  return response;
}

export async function api<T>(path: string, options?: RequestOptions): Promise<T> {
  const response = await request(path, { ...options, wait: true });
  if (response.status === 204) return null as T;
  return onTime<T>(await response.json());
}

/**
 * Like api(), but on 401/403 once reloads the on-disk token and retries.
 * Avoids the paste dialog when serve rotated the token file.
 */
export function apiWithTokenRetry<T>(path: string, options?: RequestOptions): Promise<T> {
  return withTokenRetry(() => api<T>(path, options));
}

async function withTokenRetry<T>(call: () => Promise<T>): Promise<T> {
  try {
    return await call();
  } catch (error) {
    if (!(error instanceof ApiError) || (error.status !== 401 && error.status !== 403)) {
      throw error;
    }
    clearToken();
    const next = await reloadTokenFromDisk();
    if (!next) throw error;
    return call();
  }
}

/** How a document can be shown: as pictures of its pages, or as text. */
export function fetchPreview(path: string): Promise<DocumentPreviewInfo> {
  return apiWithTokenRetry("/documents/preview", { method: "POST", body: { path } });
}

/** A picture of one page, counted from 1. */
export function fetchPage(path: string, page: number): Promise<Blob> {
  return withTokenRetry(async () =>
    (await request("/documents/page", { method: "POST", body: { path, page } })).blob(),
  );
}

export async function ask(question: string, history: ChatTurn[]) {
  return apiWithTokenRetry<AskResponse>("/ask", {
    method: "POST",
    body: { question, history, save: true },
  });
}

export async function fetchAlerts() {
  return apiWithTokenRetry<{ alerts: ExpiryAlert[]; attention: number }>("/alerts");
}

export async function claimDueNotices() {
  const data = await apiWithTokenRetry<{ notices: DueNotice[] }>("/notify/due", {
    method: "POST",
  });
  return data.notices;
}

export async function fetchSavedChat() {
  return apiWithTokenRetry<{ messages: SavedMessage[]; chat_id: number | null }>("/chat");
}

export async function fetchChats() {
  const data = await apiWithTokenRetry<{ chats: ChatSummary[]; active_id: number | null }>("/chats");
  return data;
}

export async function startNewChat() {
  return apiWithTokenRetry<{ messages: SavedMessage[]; chat_id: number | null }>("/chats", {
    method: "POST",
  });
}

export async function activateChat(id: number) {
  return apiWithTokenRetry<{ messages: SavedMessage[]; chat_id: number | null }>(
    `/chats/${id}/activate`,
    { method: "POST" },
  );
}

export async function fetchSyncEvents(after: number | null) {
  const query = after == null ? "" : `?after=${after}`;
  return apiWithTokenRetry<{ events: SyncEvent[]; latest_id: number; pending?: number; skipped?: number }>(
    `/sync/events${query}`,
  );
}

export async function fetchSkippedFiles() {
  return (await apiWithTokenRetry<{ files: SkippedFile[] }>("/sync/skipped")).files;
}

export async function setSyncFolder(path: string) {
  return apiWithTokenRetry<{ sync_dir: string }>("/sync/folder", {
    method: "PUT",
    body: { path },
  });
}

export async function deleteChat(id: number) {
  return apiWithTokenRetry<{ deleted: number }>(`/chats/${id}`, { method: "DELETE" });
}

export async function clearSavedChat() {
  return apiWithTokenRetry<{ deleted: number }>("/chat", { method: "DELETE" });
}

export async function fetchProfilePhoto() {
  const data = await apiWithTokenRetry<{ photo: string | null }>("/profile");
  return data.photo;
}

export async function saveProfilePhoto(photo: string) {
  return apiWithTokenRetry<{ photo: string | null }>("/profile", {
    method: "PUT",
    body: { photo },
  });
}

export async function exportMemory(path: string) {
  return apiWithTokenRetry<{ path: string; facts: number }>("/export/memory", {
    method: "POST",
    body: { path },
  });
}

export async function erasePersonalData() {
  return apiWithTokenRetry<{ deleted: number }>("/data", { method: "DELETE" });
}

export async function clearProfilePhoto() {
  return apiWithTokenRetry<{ deleted: number }>("/profile", { method: "DELETE" });
}

export async function fetchSetupStatus() {
  return apiWithTokenRetry<SetupStatus>("/setup/status");
}

export async function prepareEngine() {
  return apiWithTokenRetry<PrepareResponse>("/setup/prepare", { method: "POST" });
}

export async function fetchDocuments() {
  const data = await apiWithTokenRetry<{ documents: DocumentRow[] }>("/documents");
  return data.documents;
}

export async function fetchFacts() {
  const data = await apiWithTokenRetry<{ facts: FactRow[] }>("/facts");
  return data.facts;
}

export async function ingestPath(path: string) {
  return apiWithTokenRetry<{
    path: string;
    chunks_indexed: number;
    reviews: Review[];
    skipped?: string[];
  }>(
    "/ingest",
    {
      method: "POST",
      body: { path },
    },
  );
}

export async function fetchReviews(status = "pending") {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  const data = await apiWithTokenRetry<{ reviews: Review[] }>(`/reviews${query}`);
  return data.reviews;
}

export async function confirmReview(id: number, subject: string, fields: ReviewField[]) {
  return apiWithTokenRetry<{ facts: FactRow[] }>(`/reviews/${id}/confirm`, {
    method: "POST",
    body: { subject, fields },
  });
}

export async function dismissReview(id: number) {
  return apiWithTokenRetry<{ deleted: number }>(`/reviews/${id}/dismiss`, { method: "POST" });
}

export async function reindex() {
  return apiWithTokenRetry<{ documents_cleared: number; chunks_indexed: number }>("/reindex", {
    method: "POST",
    body: {},
  });
}

export async function clearIndex() {
  return apiWithTokenRetry<{ deleted: number }>("/index", { method: "DELETE" });
}

export async function rememberFact(subject: string, predicate: string, object: string) {
  return apiWithTokenRetry("/facts", {
    method: "POST",
    body: { subject, predicate, object },
  });
}

export async function deleteFact(id: number) {
  return apiWithTokenRetry(`/facts/${id}`, { method: "DELETE" });
}

export async function clearFacts() {
  return apiWithTokenRetry<{ deleted: number }>("/facts", { method: "DELETE" });
}
