import { open } from "@tauri-apps/plugin-dialog";
import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  clearFacts,
  clearIndex,
  fetchAlerts,
  fetchDocuments,
  fetchSkippedFiles,
  fetchFacts,
  fetchReviews,
  ingestPath,
  reindex,
  rememberFact,
  deleteFact,
} from "../api";
import { ConfirmDialog, type ConfirmRequest } from "../components/ConfirmDialog";
import { ExpiryTimeline } from "../components/ExpiryTimeline";
import { Icon } from "../components/Icon";
import type { DocumentRow, SkippedFile, ExpiryAlert, FactRow, MemoryTab, Review } from "../types";

async function browseForFolder(): Promise<string | null> {
  const folder = await open({
    multiple: false,
    directory: true,
    title: "Choose a folder to index",
  });
  return folder;
}

// Matches SUPPORTED_SUFFIXES in src/cogdex/memory/semantic.py.
const READABLE = [
  "pdf", "png", "jpg", "jpeg", "webp", "tif", "tiff", "heic", "heif",
  "doc", "docx", "rtf", "odt", "txt", "md", "markdown",
];

async function browseForFiles(): Promise<string[]> {
  const files = await open({
    multiple: true,
    directory: false,
    title: "Choose files to index",
    filters: [{ name: "Documents and images", extensions: READABLE }],
  });
  return files ?? [];
}

type Props = {
  /** Bumps when the folder watcher changed the index, so the lists reload. */
  syncTick: number;
  onAuthError: () => void;
  onToast: (message: string, kind?: "ok" | "bad") => void;
  onChanged: () => void;
  onNeedReview: (reviews: Review[]) => void;
  pendingReviews: number;
  onNotifyNow: () => Promise<void>;
};

function fileIcon(name: string) {
  const lower = name.toLowerCase();
  if (/\.(png|jpe?g|webp|tiff?)$/.test(lower)) return "image";
  if (/\.pdf$/.test(lower)) return "description";
  return "draft";
}

export function MemoryView({
  syncTick,
  onAuthError,
  onToast,
  onChanged,
  onNeedReview,
  pendingReviews,
  onNotifyNow,
}: Props) {
  const [tab, setTab] = useState<MemoryTab>("files");
  const [documents, setDocuments] = useState<DocumentRow[]>([]);
  const [skipped, setSkipped] = useState<SkippedFile[]>([]);
  const [facts, setFacts] = useState<FactRow[]>([]);
  const [alerts, setAlerts] = useState<ExpiryAlert[]>([]);
  const [ingest, setIngest] = useState("");
  const [about, setAbout] = useState("");
  const [label, setLabel] = useState("");
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<ConfirmRequest | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const pickerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!pickerOpen) return;
    const close = (event: MouseEvent | KeyboardEvent) => {
      const dismiss =
        event instanceof KeyboardEvent
          ? event.key === "Escape"
          : !pickerRef.current?.contains(event.target as Node);
      if (dismiss) setPickerOpen(false);
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", close);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("keydown", close);
    };
  }, [pickerOpen]);

  async function wrap(labelBusy: string, work: () => Promise<void>) {
    setBusy(labelBusy);
    try {
      await work();
      onChanged();
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAuthError();
      }
      onToast(error instanceof Error ? error.message : "Request failed", "bad");
    } finally {
      setBusy(null);
    }
  }

  function runIngest(...paths: string[]) {
    if (!paths.length) return;
    void wrap("Indexing…", async () => {
      let chunks = 0;
      const reviews: Review[] = [];
      const failed: string[] = [];
      for (const path of paths) {
        try {
          const result = await ingestPath(path);
          chunks += result.chunks_indexed;
          reviews.push(...result.reviews);
        } catch (error) {
          // One unreadable file shouldn't stop the rest; a single path keeps the real error.
          if (paths.length === 1) throw error;
          failed.push(path.split("/").pop() || path);
        }
      }
      const added = paths.length > 1 ? `${paths.length - failed.length} files, ` : "";
      onToast(
        failed.length
          ? `Indexed ${added}${chunks} chunk(s). Couldn't read: ${failed.join(", ")}`
          : `Indexed ${added}${chunks} chunk(s)`,
        failed.length ? "bad" : "ok",
      );
      setIngest("");
      await reload();
      if (reviews.length) onNeedReview(reviews);
    });
  }

  async function chooseAndIngest(kind: "files" | "folder") {
    setPickerOpen(false);
    const paths = kind === "files" ? await browseForFiles() : [await browseForFolder()];
    const chosen = paths.filter((p): p is string => !!p);
    runIngest(...chosen);
  }

  async function reload() {
    try {
      const [docs, mem, expiry, unread] = await Promise.all([
        fetchDocuments(),
        fetchFacts(),
        fetchAlerts(),
        fetchSkippedFiles(),
      ]);
      setSkipped(unread);
      setDocuments(docs);
      setFacts(mem);
      setAlerts(expiry.alerts);
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAuthError();
      }
      onToast(error instanceof Error ? error.message : "Failed to load", "bad");
    }
  }

  function saveRemember() {
    if (!about.trim() || !label.trim() || !value.trim()) {
      onToast("About, label, and value are all required", "bad");
      return;
    }
    void wrap("Saving…", async () => {
      await rememberFact(about.trim(), label.trim(), value.trim());
      setAbout("");
      setLabel("");
      setValue("");
      onToast("Remembered");
      await reload();
    });
  }

  useEffect(() => {
    void reload();
  }, [syncTick]);

  return (
    <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-10 p-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-[32px] font-semibold tracking-tight text-on-surface">Memory & Index</h1>
        <p className="max-w-[600px] text-sm text-on-surface-variant">
          Browse indexed files, confirm what was read from a passport or card, and tell Cogdex
          things to always remember.
        </p>
      </div>

      <div className="flex flex-col gap-6">
        <div className="flex gap-6 border-b border-outline-variant/20">
          {(
            [
              ["files", "Files"],
              ["memory", "Memory"],
              ["expiry", "Expiry"],
            ] as const
          ).map(([id, title]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`border-b-2 pb-2 text-lg font-medium transition ${
                tab === id
                  ? "border-primary text-primary"
                  : "border-transparent text-on-surface-variant hover:text-on-surface"
              }`}
            >
              {title}
            </button>
          ))}
        </div>

        {pendingReviews > 0 && tab !== "expiry" && (
          <button
            type="button"
            onClick={() => {
              void fetchReviews().then(onNeedReview).catch(() => undefined);
            }}
            className="flex items-start gap-3 rounded-xl border border-amber-400/20 bg-amber-400/5 px-4 py-3 text-left hover:bg-amber-400/10"
          >
            <Icon name="fact_check" className="mt-0.5 text-amber-300" />
            <div>
              <div className="text-sm font-medium text-on-surface">
                {pendingReviews} document{pendingReviews === 1 ? "" : "s"} need a look
              </div>
              <div className="text-xs text-on-surface-variant">
                We read fields from a passport or card. Save the ones that are right — a bad OCR
                read should not enter Memory.
              </div>
            </div>
          </button>
        )}

        {tab === "expiry" ? (
          <div className="rounded-xl border border-outline-variant/10 bg-surface-container p-4 shadow-sm">
            <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
              <p className="max-w-[640px] text-sm text-on-surface-variant">
                Passports warn at six months, which is the validity most countries require to travel.
                Cogdex shows the Mac banner itself while this window is open; when it is closed, a
                background check still fires at 6 months, 3 months, 1 month, and 1 week.
              </p>
              <button
                type="button"
                disabled={!!busy}
                onClick={() => {
                  void wrap("Notifying…", async () => {
                    await onNotifyNow();
                  });
                }}
                className="flex h-10 shrink-0 items-center gap-2 rounded-lg border border-outline-variant/30 px-4 text-sm font-medium text-on-surface hover:bg-surface-variant/50 disabled:opacity-50"
              >
                <Icon name="notifications" className="text-[18px]" />
                {busy === "Notifying…" ? "Sending…" : "Notify now"}
              </button>
            </div>
            <ExpiryTimeline alerts={alerts} />
          </div>
        ) : tab === "files" ? (
          <>
            <div className="flex flex-wrap items-center gap-4 rounded-xl border border-outline-variant/10 bg-surface-container-low p-4 lg:flex-nowrap">
              <div className="relative min-w-[280px] flex-1">
                <button
                  type="button"
                  title="Browse for a folder"
                  disabled={!!busy}
                  onClick={() => {
                    void (async () => {
                      const folder = await browseForFolder();
                      if (!folder) return;
                      setIngest(folder);
                    })();
                  }}
                  className="absolute left-2 top-1/2 z-10 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-md text-on-surface-variant hover:bg-surface-variant/40 hover:text-on-surface disabled:opacity-50"
                >
                  <Icon name="folder_open" className="text-[20px] opacity-80" />
                </button>
                <input
                  value={ingest}
                  onChange={(e) => setIngest(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key !== "Enter" || busy) return;
                    e.preventDefault();
                    const path = ingest.trim();
                    if (!path) {
                      onToast("Enter a path or browse for a folder", "bad");
                      return;
                    }
                    runIngest(path);
                  }}
                  placeholder="Paste a file or folder path, or click Ingest to choose…"
                  className="h-11 w-full rounded-lg border border-outline-variant/20 bg-surface-container-highest/50 py-2 pl-11 pr-4 text-sm text-on-surface outline-none placeholder:text-on-surface-variant/50 focus:border-outline"
                />
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <div ref={pickerRef} className="relative">
                  <button
                    type="button"
                    disabled={!!busy}
                    aria-haspopup="menu"
                    aria-expanded={pickerOpen}
                    onClick={() => {
                      const path = ingest.trim();
                      if (path) runIngest(path);
                      else setPickerOpen((open) => !open);
                    }}
                    className="flex h-11 items-center gap-2 rounded-lg bg-primary px-6 text-sm font-medium text-on-primary hover:opacity-90 disabled:opacity-50"
                  >
                    <Icon name="bolt" className="text-[20px]" />
                    {busy === "Indexing…" ? "Indexing…" : "Ingest"}
                  </button>
                  {pickerOpen && (
                    <div
                      role="menu"
                      className="absolute right-0 top-full z-30 mt-2 w-52 overflow-hidden rounded-xl border border-outline-variant/20 bg-surface-container-high py-1 shadow-2xl"
                    >
                      {(
                        [
                          ["files", "note_add", "Choose files…"],
                          ["folder", "create_new_folder", "Choose a folder…"],
                        ] as const
                      ).map(([kind, icon, text]) => (
                        <button
                          key={kind}
                          type="button"
                          role="menuitem"
                          onClick={() => void chooseAndIngest(kind)}
                          className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm text-on-surface hover:bg-surface-variant/50"
                        >
                          <Icon name={icon} className="text-[18px] text-on-surface-variant" />
                          {text}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  disabled={!!busy}
                  onClick={() =>
                    setConfirming({
                      title: "Rebuild the index?",
                      message:
                        "Cogdex will forget what it has read and read your Cogdex folder again. This can take a few minutes. Memory is kept.",
                      confirmLabel: "Rebuild",
                      onConfirm: () =>
                        void wrap("Rebuilding…", async () => {
                          const result = await reindex();
                          onToast(
                            `Cleared ${result.documents_cleared}, indexed ${result.chunks_indexed} chunk(s)`,
                          );
                          await reload();
                          const pending = await fetchReviews();
                          if (pending.length) onNeedReview(pending);
                        }),
                    })
                  }
                  className="flex h-11 items-center gap-2 rounded-lg border border-outline-variant/30 px-4 text-sm font-medium text-on-surface hover:bg-surface-variant/50 disabled:opacity-50"
                >
                  <Icon name="autorenew" className="text-[20px] opacity-70" />
                  Rebuild
                </button>
                <button
                  type="button"
                  title="Clear index"
                  disabled={!!busy}
                  onClick={() =>
                    setConfirming({
                      title: "Clear the index?",
                      message: (
                        <>
                          Cogdex will forget all {documents.length.toLocaleString()} indexed
                          document{documents.length === 1 ? "" : "s"} and won't be able to answer
                          from them until you ingest them again. Your files on this Mac and your
                          Memory entries are not touched.
                        </>
                      ),
                      confirmLabel: "Clear index",
                      typeToConfirm: "clear",
                      onConfirm: () =>
                        void wrap("Clearing…", async () => {
                          const result = await clearIndex();
                          onToast(`Cleared ${result.deleted} document(s)`);
                          await reload();
                        }),
                    })
                  }
                  className="flex h-11 w-11 items-center justify-center rounded-lg border border-outline-variant/30 text-on-surface-variant hover:border-error/30 hover:bg-error-container/20 hover:text-error disabled:opacity-50"
                >
                  <Icon name="delete_sweep" className="text-[20px]" />
                </button>
              </div>
            </div>

            {skipped.length > 0 && (
              <section
                aria-label="Files Cogdex couldn't read"
                className="rounded-xl border border-error/30 bg-surface-container p-4"
              >
                <h2 className="text-sm font-semibold text-on-surface">
                  Couldn’t read {skipped.length} {skipped.length === 1 ? "file" : "files"}
                </h2>
                <p className="mt-1 text-[13px] text-on-surface-variant">
                  Cogdex can’t answer from these. For a locked PDF, open it in Preview and choose
                  File → Print → Save as PDF to make an unlocked copy.
                </p>
                <ul className="mt-3 max-h-60 divide-y divide-outline-variant/10 overflow-y-auto">
                  {skipped.map((file) => (
                    <li key={file.path} title={file.path} className="flex justify-between gap-4 py-2 text-[13px]">
                      <span className="min-w-0 break-words font-mono text-on-surface">{file.name}</span>
                      <span className="flex-shrink-0 text-error">{file.reason}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <div className="overflow-hidden rounded-xl bg-surface-container shadow-sm">
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="border-b border-outline-variant/20 bg-surface-container-high">
                    <th className="w-1/2 p-4 font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
                      Filename
                    </th>
                    <th className="p-4 text-right font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
                      Chunks
                    </th>
                    <th className="p-4 text-right font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
                      Indexed at
                    </th>
                    <th className="w-16 p-4 text-center font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
                      Status
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant/10 font-mono text-[13px]">
                  {!documents.length && (
                    <tr>
                      <td colSpan={4} className="p-6 text-center text-on-surface-variant">
                        Nothing indexed yet. Ingest a file or folder above.
                      </td>
                    </tr>
                  )}
                  {documents.map((doc) => (
                    <tr key={doc.path} className="group transition hover:bg-surface-container-highest" title={doc.path}>
                      <td className="p-4">
                        <div className="flex items-center gap-2">
                          <Icon
                            name={fileIcon(doc.name)}
                            className="text-[20px] text-on-surface-variant group-hover:text-primary"
                          />
                          <span>{doc.name}</span>
                        </div>
                      </td>
                      <td className="p-4 text-right text-on-surface-variant">
                        {doc.chunks.toLocaleString()}
                      </td>
                      <td className="p-4 text-right text-on-surface-variant">
                        {(doc.indexed_at || "").slice(0, 10)}
                      </td>
                      <td className="p-4 text-center">
                        <div className="mx-auto h-2 w-2 rounded-full bg-secondary shadow-[0_0_8px_rgba(78,222,163,0.6)]" />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <>
            <form
              className="flex flex-wrap items-center gap-4 rounded-xl border border-outline-variant/10 bg-surface-container-low p-4 lg:flex-nowrap"
              onSubmit={(e) => {
                e.preventDefault();
                if (!busy) saveRemember();
              }}
            >
              <input
                value={about}
                onChange={(e) => setAbout(e.target.value)}
                placeholder="About (e.g. Dylan)"
                className="h-11 min-w-[180px] flex-1 rounded-lg border border-outline-variant/20 bg-surface-container-highest/50 px-4 text-sm outline-none placeholder:text-on-surface-variant/50"
              />
              <input
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                placeholder="Label (e.g. blood type)"
                className="h-11 min-w-[160px] flex-1 rounded-lg border border-outline-variant/20 bg-surface-container-highest/50 px-4 text-sm outline-none placeholder:text-on-surface-variant/50"
              />
              <input
                value={value}
                onChange={(e) => setValue(e.target.value)}
                placeholder="Value (e.g. O+)"
                className="h-11 min-w-[160px] flex-1 rounded-lg border border-outline-variant/20 bg-surface-container-highest/50 px-4 text-sm outline-none placeholder:text-on-surface-variant/50"
              />
              <div className="flex shrink-0 items-center gap-2">
                <button
                  type="submit"
                  disabled={!!busy}
                  className="flex h-11 items-center gap-2 rounded-lg bg-primary px-6 text-sm font-medium text-on-primary hover:opacity-90 disabled:opacity-50"
                >
                  <Icon name="bolt" className="text-[20px]" />
                  Remember
                </button>
                <button
                  type="button"
                  title="Clear all"
                  disabled={!!busy}
                  onClick={() =>
                    setConfirming({
                      title: "Forget everything in Memory?",
                      message: (
                        <>
                          All {facts.length.toLocaleString()} saved item
                          {facts.length === 1 ? "" : "s"}, including ones you typed in yourself,
                          will be deleted. This can't be undone.
                        </>
                      ),
                      confirmLabel: "Forget all",
                      typeToConfirm: "clear",
                      onConfirm: () =>
                        void wrap("Clearing…", async () => {
                          const result = await clearFacts();
                          onToast(`Forgot ${result.deleted} item(s)`);
                          await reload();
                        }),
                    })
                  }
                  className="flex h-11 w-11 items-center justify-center rounded-lg border border-outline-variant/30 text-on-surface-variant hover:border-error/30 hover:bg-error-container/20 hover:text-error disabled:opacity-50"
                >
                  <Icon name="delete_sweep" className="text-[20px]" />
                </button>
              </div>
            </form>

            <div className="overflow-hidden rounded-xl bg-surface-container shadow-sm">
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="border-b border-outline-variant/20 bg-surface-container-high">
                    <th className="p-4 font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
                      About
                    </th>
                    <th className="p-4 font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
                      Label
                    </th>
                    <th className="p-4 font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
                      Value
                    </th>
                    <th className="p-4 text-right font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
                      Indexed At
                    </th>
                    <th className="p-4 text-right font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
                      Action
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant/10 font-mono text-[13px]">
                  {!facts.length && (
                    <tr>
                      <td colSpan={5} className="p-6 text-center text-on-surface-variant">
                        Nothing remembered yet. These are included in every chat answer.
                      </td>
                    </tr>
                  )}
                  {facts.map((fact) => (
                    <tr key={fact.id} className="group transition hover:bg-surface-container-highest">
                      <td className="p-4">
                        <div className="flex items-center gap-2">
                          <Icon
                            name="person"
                            className="text-[20px] text-on-surface-variant group-hover:text-primary"
                          />
                          {fact.subject}
                        </div>
                      </td>
                      <td className="p-4">
                        <span className="rounded border border-outline-variant/10 bg-surface-variant/50 px-2 py-1 text-primary-fixed-dim">
                          {fact.predicate}
                        </span>
                      </td>
                      <td className="p-4 text-on-surface-variant">{fact.object}</td>
                      <td className="p-4 text-right text-on-surface-variant">
                        {(fact.created_at || "").slice(0, 10) || "—"}
                      </td>
                      <td className="p-4 text-right">
                        <button
                          type="button"
                          className="text-on-surface-variant hover:text-error"
                          onClick={() => {
                            void wrap("Removing…", async () => {
                              await deleteFact(fact.id);
                              onToast(`Forgot #${fact.id}`);
                              await reload();
                            });
                          }}
                        >
                          Remove
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
      <ConfirmDialog request={confirming} onClose={() => setConfirming(null)} />
    </div>
  );
}
