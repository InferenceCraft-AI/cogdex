import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  activateChat,
  clearToken,
  deleteChat,
  ensureBackend,
  fetchAlerts,
  fetchAppLocation,
  fetchChats,
  fetchDocuments,
  fetchFacts,
  fetchReviews,
  fetchSavedChat,
  fetchSetupStatus,
  fetchSkippedFiles,
  fetchSyncEvents,
  ingestPath,
  startNewChat,
  reloadTokenFromDisk,
  setToken,
} from "./api";
import { bellItems, clearSeen } from "./bell";
import { Bell } from "./components/Bell";
import { DocumentPreview } from "./components/DocumentPreview";
import { ConfirmDialog, type ConfirmRequest } from "./components/ConfirmDialog";
import { UpdateBanner } from "./components/UpdateBanner";
import { ReportIssue } from "./components/ReportIssue";
import { MoveToApplications } from "./components/MoveToApplications";
import { ReviewDialog } from "./components/ReviewDialog";
import { deliverDueNotices, notifyIfInBackground } from "./notifications";
import { changedPaths, describeSyncEvents, readyToAnnounce } from "./syncEvents";
import { FolderPaused } from "./components/FolderPaused";
import { Sidebar } from "./components/Sidebar";
import { Toast } from "./components/Toast";
import { chooseDocuments } from "./files";
import { docTitle, plural } from "./labels";
import { suggestions } from "./suggestions";
import { DropOverlay } from "./components/DropOverlay";
import { useFileDrop } from "./hooks/useFileDrop";
import { useShortcuts } from "./hooks/useShortcuts";
import { useViewHistory } from "./hooks/useViewHistory";
import type {
  AskResponse,
  ChatSummary,
  ConnState,
  Library,
  Review,
  SavedMessage,
  SetupStatus,
  SyncEvent,
} from "./types";
import { ChatView } from "./views/ChatView";
import { DocumentsView } from "./views/DocumentsView";
import { HomeView } from "./views/HomeView";
import { PeopleView } from "./views/PeopleView";
import { RemindersView } from "./views/RemindersView";
import { SettingsView } from "./views/SettingsView";
import { SetupWizard } from "./views/SetupWizard";

const EMPTY: Library = { documents: [], facts: [], alerts: [], skipped: [] };

export default function App() {
  const { view, setView, back, forward } = useViewHistory("home");
  const [status, setStatus] = useState<SetupStatus | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);
  const [settingUp, setSettingUp] = useState(false);
  const [needsMove, setNeedsMove] = useState(false);
  const [booting, setBooting] = useState(true);
  const [showWizard, setShowWizard] = useState(false);
  const [tokenOpen, setTokenOpen] = useState(false);
  const [tokenDraft, setTokenDraft] = useState("");
  const toastTimer = useRef<number | undefined>(undefined);
  const [toast, setToast] = useState<{ message: string; kind: "ok" | "bad" } | null>(null);
  const [savedChat, setSavedChat] = useState<SavedMessage[]>([]);
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [chatKey, setChatKey] = useState(0);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [reviewOpen, setReviewOpen] = useState(false);
  // "Not now" holds until the files being read are done, not until the next one.
  const reviewLater = useRef(false);
  const [preview, setPreview] = useState<string | null>(null);
  const [library, setLibrary] = useState<Library>(EMPTY);
  const [adding, setAdding] = useState(false);
  // The chat on screen. An answer can arrive after another one was opened.
  const openChat = useRef<number | null>(null);
  const handedQuestion = useRef<string | null>(null);
  const [confirming, setConfirming] = useState<ConfirmRequest | null>(null);

  const restoreChat = useCallback(async () => {
    try {
      const [open, listed] = await Promise.all([fetchSavedChat(), fetchChats()]);
      openChat.current = open.chat_id;
      setSavedChat(open.messages);
      setChats(listed.chats);
      setChatKey((k) => k + 1);
    } catch {
      // A chat that can't be restored just starts empty.
    }
  }, []);

  // Deleting everything must also clear the questions already on screen.
  useEffect(() => {
    const reload = () => {
      clearSeen();
      void restoreChat();
    };
    window.addEventListener("cogdex-data-erased", reload);
    return () => window.removeEventListener("cogdex-data-erased", reload);
  }, [restoreChat]);

  const refreshChats = useCallback(async () => {
    try {
      setChats((await fetchChats()).chats);
    } catch {
      /* list is optional chrome */
    }
  }, []);

  const showToast = useCallback((message: string, kind: "ok" | "bad" = "ok") => {
    setToast({ message, kind });
    // An earlier message's timer must not take this one away early.
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), kind === "bad" ? 7000 : 3600);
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
      const [documents, facts, expiry, skipped] = await Promise.all([
        fetchDocuments(),
        fetchFacts(),
        fetchAlerts(),
        fetchSkippedFiles(),
      ]);
      setLibrary({ documents, facts, alerts: expiry.alerts, skipped });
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
  // show up (counts, Files list, passport reviews) on their own.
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
    // Changes seen but not announced yet, while more files are still being read.
    let gathered: SyncEvent[] = [];
    let since = 0;
    const announce = () => {
      const events = gathered;
      gathered = [];
      localStorage.setItem(KEY, String(after));
      const message = describeSyncEvents(events);
      if (document.hasFocus()) {
        showToast(message, events.some((e) => e.kind === "skipped") ? "bad" : "ok");
      } else {
        unseen.push(message);
        void notifyIfInBackground(message);
      }
    };

    async function poll() {
      if (running || stopped) return;
      running = true;
      try {
        const { events, latest_id, pending, skipped } = await fetchSyncEvents(after);
        setSyncPending(pending ?? 0);
        setSyncSkipped(skipped ?? 0);
        if (stopped) return;
        after = latest_id;
        if (events.length && !gathered.length) since = Date.now();
        gathered.push(...events);
        if (!gathered.length) localStorage.setItem(KEY, String(latest_id));
        else if (readyToAnnounce(events.length, pending ?? 0, Date.now() - since)) announce();
        if (!events.length) {
          if (!pending) reviewLater.current = false;
          return;
        }

        await refreshStatus();
        const changed = changedPaths(events);
        if (!reviewLater.current && (await fetchReviews()).some((review) => changed.has(review.path))) {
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
      openChat.current = created.chat_id;
      setSavedChat(created.messages);
      setChatKey((k) => k + 1);
      setView("chat");
      setShowWizard(false);
      await refreshChats();
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Couldn't start a new chat", "bad");
    }
  }, [refreshChats, setView, showToast]);

  async function onOpenChat(id: number) {
    try {
      const opened = await activateChat(id);
      openChat.current = opened.chat_id;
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
          “{chat.title}” and its messages will be removed. Your documents and saved
          details are not affected.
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
    void refreshChats();
    // The first question of all creates its chat.
    openChat.current ??= result.chat_id ?? null;
    // Asked in a chat that is no longer open: it is saved there.
    if (result.chat_id != null && result.chat_id !== openChat.current) return;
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
  }

  async function onAsk(question: string) {
    handedQuestion.current = question;
    if (savedChat.length) {
      await onNewChat();
    } else {
      setChatKey((k) => k + 1);
      setView("chat");
    }
  }

  async function onAdd(kind: "files" | "folder") {
    const paths = await chooseDocuments(kind);
    if (paths.length) await addPaths(paths, kind);
  }

  async function addPaths(paths: string[], kind: "files" | "folder") {
    setAdding(true);
    const failed: string[] = [];
    let reason = "";
    try {
      for (const path of paths) {
        try {
          const { skipped = [] } = await ingestPath(path);
          failed.push(...skipped.map(docTitle));
        } catch (error) {
          failed.push(docTitle(path.split("/").pop() || path));
          reason = error instanceof Error ? error.message : "";
        }
      }
      await refreshStatus();
      const added = paths.length - failed.length;
      const done = kind === "folder" ? "Folder added" : `Added ${plural(added, "document")}`;
      const unread = failed.length > 3 ? plural(failed.length, "file") : failed.join(", ");
      if (!failed.length) showToast(done);
      else if (paths.length === 1 && reason) showToast(`Couldn’t add ${failed[0]}. ${reason}`, "bad");
      else showToast(`${done}. Couldn’t read ${unread}`, "bad");
      const pending = await fetchReviews();
      if (pending.some((review) => paths.some((path) => review.path.startsWith(path)))) {
        setReviews(pending);
        setReviewOpen(true);
      }
    } catch (error) {
      showToast(error instanceof Error ? error.message : "Couldn’t add those documents", "bad");
    } finally {
      setAdding(false);
    }
  }

  const asked = suggestions(library);
  const folderNotice = status?.sync_paused ? (
    <FolderPaused syncDir={status.sync_dir} onResumed={refreshStatus} onToast={showToast} />
  ) : null;

  // The window itself scrolls, so a new page would open as far down as the last one.
  useLayoutEffect(() => {
    // Braces matter: newer browsers return a promise here, and React would
    // take it for a clean-up function and blank the window.
    window.scrollTo(0, 0);
  }, [view, showWizard]);

  // Another page, or a document that has since been removed, closes the panel.
  useEffect(() => setPreview(null), [view, showWizard]);
  const previewing =
    preview && library.documents.some((doc) => doc.path === preview) ? preview : null;
  useEffect(() => {
    if (!previewing || reviewOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPreview(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [previewing, reviewOpen]);

  // Shortcuts and drops wait while a dialog is open or the app isn't running yet.
  const usable = !booting && !bootError && !!status && !reviewOpen && !confirming && !tokenOpen;
  const go = (move: () => void) => {
    setShowWizard(false);
    move();
  };
  useShortcuts(usable, {
    onNewChat: () => void onNewChat(),
    onSettings: () => go(() => setView("settings")),
    onSearch: () => {
      go(() => setView("documents"));
      requestAnimationFrame(() => document.getElementById("document-search")?.focus());
    },
    onBack: () => go(back),
    onForward: () => go(forward),
  });
  const dropping = useFileDrop(usable && !adding, (paths) => {
    // A name with no extension is taken to be a folder, for the message afterwards.
    const folder = paths.some((path) => !/\.[a-z0-9]{1,8}$/i.test(path));
    void addPaths(paths, folder ? "folder" : "files");
  });

  if (needsMove) return <MoveToApplications />;

  return (
    <div className="min-h-full text-on-surface">
      <Sidebar
        view={view}
        onNavigate={(next) => {
          setShowWizard(false);
          setView(next);
        }}
        documents={status?.documents ?? null}
        attention={library.alerts.filter((a) => a.status !== "ok" && a.days_left >= -90).length}
        sync={
          !bootError && (settingUp || status?.download)
            ? "setup"
            : conn === "bad" || bootError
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
        onToast={showToast}
      />

      <div
        className={`ml-sidebar min-h-screen bg-surface ${
          previewing ? "lg:pr-[calc((100vw-var(--spacing-sidebar))*0.46)]" : ""
        }`}
      >
        {!bootError && !showWizard && !!status && (
          <header className="sticky top-0 z-40 flex h-13 items-center justify-end bg-surface px-5">
            <Bell
              items={bellItems({ ...library, reviews })}
              onOpenItem={(kind) => {
                if (kind === "reviews") setReviewOpen(true);
                else setView(kind === "expiry" ? "reminders" : "documents");
              }}
            />
          </header>
        )}
        <main>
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
              onBusy={setSettingUp}
              onAuthError={() => setTokenOpen(true)}
              onClose={() => {
                sessionStorage.setItem("cogdex.wizardDismissed", "1");
                setShowWizard(false);
                setView("settings");
              }}
              onStartIndexing={() => {
                sessionStorage.setItem("cogdex.wizardDismissed", "1");
                setShowWizard(false);
                setView("home");
              }}
            />
          )}

          {!bootError && !showWizard && view === "home" && !!status && (
            <HomeView
              library={library}
              ready={conn === "ok"}
              adding={adding}
              syncDir={status?.sync_dir ?? null}
              folderNotice={folderNotice}
              pendingReviews={reviews.length}
              onAsk={(question) => void onAsk(question)}
              onAdd={(kind) => void onAdd(kind)}
              onOpenReviews={() => setReviewOpen(true)}
              onNavigate={setView}
              previewing={previewing}
              onPreview={setPreview}
            />
          )}
          {!bootError && !showWizard && view === "home" && !status && (
            <p className="flex h-screen animate-pulse items-center justify-center text-sm text-on-surface-variant">
              Opening your documents…
            </p>
          )}
          {!bootError && !showWizard && view === "chat" && (
            <ChatView
              key={chatKey}
              saved={savedChat}
              takeQuestion={() => {
                const question = handedQuestion.current;
                handedQuestion.current = null;
                return question;
              }}
              suggestions={asked}
              onExchange={onExchange}
              onAuthError={() => setTokenOpen(true)}
              onToast={showToast}
            />
          )}
          {!bootError && !showWizard && view === "documents" && (
            <DocumentsView
              documents={library.documents}
              skipped={library.skipped}
              syncDir={status?.sync_dir ?? null}
              folderMissing={!!status?.sync_dir_missing}
              folderNotice={folderNotice}
              adding={adding}
              pendingReviews={reviews.length}
              onAdd={(kind) => void onAdd(kind)}
              onOpenReviews={() => setReviewOpen(true)}
              previewing={previewing}
              onPreview={setPreview}
            />
          )}
          {!bootError && !showWizard && view === "people" && (
            <PeopleView facts={library.facts} onChanged={refreshStatus} onToast={showToast} />
          )}
          {!bootError && !showWizard && view === "reminders" && (
            <RemindersView alerts={library.alerts} previewing={previewing} onPreview={setPreview} />
          )}
          {!bootError && !showWizard && view === "settings" && (
            <SettingsView
              status={status}
              ready={conn === "ok"}
              onChanged={refreshStatus}
              onToast={showToast}
              onOpenWizard={() => {
                sessionStorage.removeItem("cogdex.wizardDismissed");
                setShowWizard(true);
              }}
            />
          )}
        </main>
      </div>

      {previewing && (
        <aside className="fixed inset-y-0 left-sidebar right-0 z-40 border-l border-outline-variant/50 lg:left-auto lg:w-[calc((100vw-var(--spacing-sidebar))*0.46)]">
          <DocumentPreview path={previewing} onClose={() => setPreview(null)} />
        </aside>
      )}

      {reviewOpen && reviews.length > 0 && (
        <ReviewDialog
          reviews={reviews}
          onClose={() => {
            reviewLater.current = true;
            setReviewOpen(false);
          }}
          onDone={() => setReviewOpen(false)}
          onChanged={() => void refreshStatus()}
          onToast={showToast}
        />
      )}

      {dropping && <DropOverlay />}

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
