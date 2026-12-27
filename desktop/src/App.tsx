import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ApiError,
  activateChat,
  clearToken,
  deleteChat,
  ensureBackend,
  fetchAppLocation,
  fetchChats,
  fetchReviews,
  fetchSavedChat,
  fetchSetupStatus,
  fetchSyncEvents,
  startNewChat,
  reloadTokenFromDisk,
  setToken,
} from "./api";
import { ConfirmDialog, type ConfirmRequest } from "./components/ConfirmDialog";
import { UpdateBanner } from "./components/UpdateBanner";
import { ReportIssue } from "./components/ReportIssue";
import { MoveToApplications } from "./components/MoveToApplications";
import { ReviewDialog } from "./components/ReviewDialog";
import { deliverDueNotices, notifyIfInBackground } from "./notifications";
import { changedPaths, describeSyncEvents } from "./syncEvents";
import { Sidebar } from "./components/Sidebar";
import { Toast } from "./components/Toast";
import { Topbar } from "./components/Topbar";
import type {
  AskResponse,
  ChatSummary,
  ConnState,
  Review,
  SavedMessage,
  SetupStatus,
  ViewId,
} from "./types";
import { ChatView } from "./views/ChatView";
import { MemoryView } from "./views/MemoryView";
import { SetupView } from "./views/SetupView";
import { SetupWizard } from "./views/SetupWizard";

export default function App() {
  const [view, setView] = useState<ViewId>("chat");
  const [status, setStatus] = useState<SetupStatus | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);
  const [needsMove, setNeedsMove] = useState(false);
  const [booting, setBooting] = useState(true);
  const [showWizard, setShowWizard] = useState(false);
  const [tokenOpen, setTokenOpen] = useState(false);
  const [tokenDraft, setTokenDraft] = useState("");
  const [toast, setToast] = useState<{ message: string; kind: "ok" | "bad" } | null>(null);
  const [savedChat, setSavedChat] = useState<SavedMessage[]>([]);
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [chatKey, setChatKey] = useState(0);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [reviewOpen, setReviewOpen] = useState(false);
  const [confirming, setConfirming] = useState<ConfirmRequest | null>(null);

  const restoreChat = useCallback(async () => {
    try {
      const [messages, listed] = await Promise.all([fetchSavedChat(), fetchChats()]);
      setSavedChat(messages);
      setChats(listed.chats);
      setChatKey((k) => k + 1);
    } catch {
      // A chat that can't be restored just starts empty.
    }
  }, []);

  const refreshChats = useCallback(async () => {
    try {
      setChats((await fetchChats()).chats);
    } catch {
      /* list is optional chrome */
    }
  }, []);

  const showToast = useCallback((message: string, kind: "ok" | "bad" = "ok") => {
    setToast({ message, kind });
    window.setTimeout(() => setToast(null), kind === "bad" ? 7000 : 3600);
  }, []);

  const loadReviews = useCallback(async () => {
    try {
      setReviews(await fetchReviews());
    } catch {
      setReviews([]);
    }
  }, []);

  const refreshStatus = useCallback(async () => {
    try {
      const next = await fetchSetupStatus();
      setStatus(next);
      setBootError(null);
      await loadReviews();
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        setTokenOpen(true);
        return;
      }
      throw error;
    }
  }, [loadReviews]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        // Before anything starts: a backend launched from the disk image would
        // register expiry reminders that point at it, and vanish on eject.
        if ((await fetchAppLocation()).needsMove) {
          if (!cancelled) {
            setNeedsMove(true);
            setBooting(false);
          }
          return;
        }
        // Drop any stale browser token; prefer env / api_token file from ensure_backend.
        clearToken();
        const info = await ensureBackend();
        if (cancelled) return;
        if (!info.token) {
          const fromDisk = await reloadTokenFromDisk();
          if (!fromDisk) {
            setTokenOpen(true);
            setBooting(false);
            return;
          }
        }
        await refreshStatus();
        if (!cancelled) {
          setTokenOpen(false);
          showToast(info.message);
          await restoreChat();
          void deliverDueNotices();
        }
      } catch (error) {
        if (!cancelled) {
          // Last chance: reload token file and retry status once.
          try {
            const recovered = await reloadTokenFromDisk();
            if (recovered) {
              await refreshStatus();
              setTokenOpen(false);
              showToast("Cogdex is ready");
              await restoreChat();
              void deliverDueNotices();
              return;
            }
          } catch {
            /* fall through */
          }
          if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
            setTokenOpen(true);
          } else {
            setBootError(
              error instanceof Error ? error.message : "Cogdex couldn’t start. Quit and reopen.",
            );
          }
        }
      } finally {
        if (!cancelled) setBooting(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshStatus, restoreChat, showToast]);

  // The folder watcher works in the background; poll what it changed so new files
  // show up (counts, Files list, passport reviews) without pressing Refresh.
  const [syncTick, setSyncTick] = useState(0);
  const [syncPending, setSyncPending] = useState(0);
  const [syncSkipped, setSyncSkipped] = useState(0);
  const backendUp = !!status && !booting && !bootError;
  useEffect(() => {
    if (!backendUp) return;
    const KEY = "cogdex.syncEventId";
    const stored = localStorage.getItem(KEY);
    // Remember the position across launches, so files the watcher caught up on
    // while starting (added while Cogdex was closed) are still announced.
    let after: number | null = stored == null ? null : Number(stored);
    let stopped = false;
    let running = false;
    // Changes usually happen while the user is in Finder. A toast shown then is
    // gone before they look back, so hold it until the window is in front again.
    const unseen: string[] = [];
    const showUnseen = () => {
      if (!unseen.length) return;
      showToast(unseen.splice(0).join(" · "));
    };
    window.addEventListener("focus", showUnseen);

    async function poll() {
      if (running || stopped) return;
      running = true;
      try {
        const { events, latest_id, pending, skipped } = await fetchSyncEvents(after);
        setSyncPending(pending ?? 0);
        setSyncSkipped(skipped ?? 0);
        after = latest_id;
        localStorage.setItem(KEY, String(latest_id));
        if (!events.length || stopped) return;

        const message = describeSyncEvents(events);
        if (document.hasFocus()) {
          showToast(message, events.some((e) => e.kind === "skipped") ? "bad" : "ok");
        } else {
          unseen.push(message);
          void notifyIfInBackground(message);
        }
        setSyncTick((n) => n + 1);
        await refreshStatus();
        const changed = changedPaths(events);
        if ((await fetchReviews()).some((review) => changed.has(review.path))) {
          setReviewOpen(true);
        }
      } catch {
        /* the next poll tries again */
      } finally {
        running = false;
      }
    }

    void poll();
    const timer = window.setInterval(() => void poll(), 4000);
    return () => {
      stopped = true;
      window.clearInterval(timer);
      window.removeEventListener("focus", showUnseen);
    };
  }, [backendUp, refreshStatus, showToast]);

  const conn: ConnState = useMemo(() => {
    if (booting || !status) return "pending";
    const ready =
      status.engine_ready ||
      (status.ollama_reachable && status.models.every((m) => m.present));
    if (ready) return "ok";
    if (status.ollama_reachable) return "pending";
    return "bad";
  }, [booting, status]);

  const connLabel = useMemo(() => {
    if (booting) return "STARTING";
    if (!status) return "OFFLINE";
    if (status.engine_ready || (status.ollama_reachable && status.models.every((m) => m.present))) {
      return "READY";
    }
    if (status.ollama_reachable) return "SETTING UP";
    return "OFFLINE";
  }, [booting, status]);

  const engineLabel = useMemo(() => {
    if (!status) return "Starting Cogdex…";
    if (status.engine_ready || (status.ollama_reachable && status.models.every((m) => m.present))) {
      return "Running on this Mac";
    }
    return status.user_message || "Setting up on this Mac…";
  }, [status]);

  useEffect(() => {
    if (!status || booting || bootError) return;
    const incomplete =
      !status.ollama_reachable || status.models.some((m) => !m.present);
    const dismissed = sessionStorage.getItem("cogdex.wizardDismissed") === "1";
    if (incomplete && !dismissed) setShowWizard(true);
  }, [status, booting, bootError]);

  const onNewChat = useCallback(async () => {
    try {
      const created = await startNewChat();
      setSavedChat(created.messages);
      setChatKey((k) => k + 1);
      setView("chat");
      setShowWizard(false);
      await refreshChats();
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Couldn't start a new chat", "bad");
    }
  }, [refreshChats, showToast]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey) return;
      if (event.key.toLowerCase() !== "n") return;
      if (event.repeat) return;
      event.preventDefault();
      void onNewChat();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onNewChat]);

  async function onOpenChat(id: number) {
    try {
      const opened = await activateChat(id);
      setSavedChat(opened.messages);
      setChatKey((k) => k + 1);
      setView("chat");
      await refreshChats();
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Couldn't open that chat", "bad");
    }
  }

  function onDeleteChat(chat: ChatSummary) {
    setConfirming({
      title: "Delete this chat?",
      message: (
        <>
          “{chat.title}” and its messages will be removed. Your documents and Memory are not
          affected.
        </>
      ),
      confirmLabel: "Delete chat",
      onConfirm: () =>
        void (async () => {
          try {
            await deleteChat(chat.id);
            await restoreChat();
            showToast("Chat deleted");
          } catch (error) {
            showToast(error instanceof Error ? error.message : "Couldn't delete that chat", "bad");
          }
        })(),
    });
  }

  function onExchange(question: string, result: AskResponse) {
    setSavedChat((prev) => [
      ...prev,
      { role: "user", content: question, citations: [], sources: [] },
      {
        role: "assistant",
        content: result.answer,
        citations: result.citations,
        sources: result.sources,
      },
    ]);
    void refreshChats();
  }

  if (needsMove) return <MoveToApplications />;

  return (
    <div className="min-h-full bg-surface text-on-surface">
      <Sidebar
        view={view}
        onNavigate={(next) => {
          setShowWizard(false);
          setView(next);
        }}
        documents={status?.documents ?? null}
        chunks={status?.chunks ?? null}
        facts={status?.facts ?? null}
        sync={
          conn === "bad" || bootError
            ? "offline"
            : booting || !status
              ? "starting"
              : syncPending > 0
                ? "reading"
                : "ok"
        }
        syncSkipped={syncSkipped}
        syncDir={status?.sync_dir ?? null}
        chats={chats}
        onOpenChat={(id) => void onOpenChat(id)}
        onNewChat={() => void onNewChat()}
        onDeleteChat={onDeleteChat}
      />

      <div className="min-h-screen pl-sidebar">
        <Topbar
          conn={conn}
          connLabel={connLabel}
          alertsKey={status && !booting ? `${status.documents}:${status.chunks}` : ""}
          pendingReviews={reviews.length}
          showTitle={view === "chat" && !showWizard && !bootError}
          showNewChat={view === "chat" && savedChat.length > 0 && !showWizard}
          onNewChat={() => void onNewChat()}
          onToast={showToast}
          onOpenReviews={() => setReviewOpen(true)}
          onRefresh={() => {
            void refreshStatus()
              .then(() => showToast("Refreshed"))
              .catch((error) =>
                showToast(error instanceof Error ? error.message : "Refresh failed", "bad"),
              );
          }}
        />

        <main className="pt-16">
          {bootError && (
            <div className="mx-auto max-w-content px-6 py-10">
              <div className="rounded-2xl border border-error/30 bg-error-container/20 p-6 text-error">
                <h2 className="mb-2 text-lg font-semibold">Cogdex couldn’t start</h2>
                <p className="text-sm opacity-90">{bootError}</p>
                <p className="mt-3 text-sm text-on-surface-variant">
                  Quit the app and open it again. Your files stay on this Mac.
                </p>
                <ReportIssue className="mt-5 rounded-xl border border-outline-variant/20 px-4" />
              </div>
            </div>
          )}

          {!bootError && showWizard && (
            <SetupWizard
              status={status}
              onStatus={setStatus}
              onAuthError={() => setTokenOpen(true)}
              onClose={() => {
                sessionStorage.setItem("cogdex.wizardDismissed", "1");
                setShowWizard(false);
                setView("setup");
              }}
              onStartIndexing={() => {
                sessionStorage.setItem("cogdex.wizardDismissed", "1");
                setShowWizard(false);
                setView("memory");
              }}
            />
          )}

          {!bootError && !showWizard && view === "chat" && (
            <ChatView
              key={chatKey}
              saved={savedChat}
              onExchange={onExchange}
              engineLabel={engineLabel}
              engineOk={conn === "ok"}
              onAuthError={() => setTokenOpen(true)}
              onToast={showToast}
            />
          )}
          {!bootError && !showWizard && view === "memory" && (
            <MemoryView
              syncTick={syncTick}
              onAuthError={() => setTokenOpen(true)}
              onToast={showToast}
              onChanged={() => void refreshStatus()}
              pendingReviews={reviews.length}
              onNeedReview={(pending) => {
                setReviews(pending);
                setReviewOpen(true);
              }}
              onNotifyNow={async () => {
                try {
                  const count = await deliverDueNotices();
                  showToast(
                    count
                      ? `Sent ${count} notification${count === 1 ? "" : "s"} from Cogdex`
                      : "No expiry alerts due. macOS may also need notification permission for Cogdex.",
                  );
                } catch (error) {
                  showToast(error instanceof Error ? error.message : "Couldn't notify", "bad");
                }
              }}
            />
          )}
          {!bootError && !showWizard && view === "setup" && (
            <SetupView
              status={status}
              onStatus={setStatus}
              onAuthError={() => setTokenOpen(true)}
              onToast={showToast}
              onOpenWizard={() => {
                sessionStorage.removeItem("cogdex.wizardDismissed");
                setShowWizard(true);
              }}
            />
          )}
        </main>
      </div>

      {reviewOpen && reviews.length > 0 && (
        <ReviewDialog
          reviews={reviews}
          onClose={() => setReviewOpen(false)}
          onChanged={() => void refreshStatus()}
          onToast={showToast}
        />
      )}

      <ConfirmDialog request={confirming} onClose={() => setConfirming(null)} />

      <Toast message={toast?.message ?? null} kind={toast?.kind} />
      <UpdateBanner />

      {tokenOpen && (
        <div className="fixed inset-0 z-[200] flex items-center justify-center bg-black/60 p-6">
          <div className="w-full max-w-md rounded-2xl border border-outline-variant/20 bg-surface-container p-6">
            <h3 className="mb-2 text-lg font-semibold">Cogdex couldn’t connect</h3>
            <p className="mb-4 text-sm text-on-surface-variant">
              Quit the app and open it again. Setup will continue automatically.
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-on-primary"
                onClick={() => {
                  void (async () => {
                    const next = await reloadTokenFromDisk();
                    if (!next) {
                      showToast("Still couldn’t connect. Quit and reopen Cogdex.", "bad");
                      return;
                    }
                    try {
                      await refreshStatus();
                      setTokenOpen(false);
                      showToast("Cogdex is ready");
                    } catch {
                      showToast("Still couldn’t connect. Quit and reopen Cogdex.", "bad");
                    }
                  })();
                }}
              >
                Try again
              </button>
              <details className="w-full pt-2">
                <summary className="cursor-pointer text-xs text-on-surface-variant">
                  Advanced
                </summary>
                <form
                  className="mt-3"
                  onSubmit={(e) => {
                    e.preventDefault();
                    setToken(tokenDraft);
                    setTokenOpen(false);
                    void refreshStatus()
                      .then(() => showToast("Cogdex is ready"))
                      .catch(() =>
                        showToast("Still couldn’t connect. Quit and reopen Cogdex.", "bad"),
                      );
                  }}
                >
                  <input
                    value={tokenDraft}
                    onChange={(e) => setTokenDraft(e.target.value)}
                    placeholder="Paste local key…"
                    className="mb-3 w-full rounded-lg border border-outline-variant/30 bg-surface-container-lowest px-3 py-2 font-mono text-sm outline-none focus:border-outline"
                  />
                  <button
                    type="submit"
                    className="rounded-lg border border-outline-variant/30 px-4 py-2 text-sm text-on-surface"
                  >
                    Save
                  </button>
                </form>
              </details>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
