import { openPath, revealItemInDir } from "@tauri-apps/plugin-opener";
import { BrandMark } from "./BrandMark";
import { Icon } from "./Icon";
import type { ChatSummary, ViewId } from "../types";

type Props = {
  view: ViewId;
  onNavigate: (view: ViewId) => void;
  documents: number | null;
  chunks: number | null;
  facts: number | null;
  sync: SyncState;
  /** Files in the watched folder that could not be read. */
  syncSkipped: number;
  syncDir: string | null;
  chats: ChatSummary[];
  onOpenChat: (id: number) => void;
  onNewChat: () => void;
  onDeleteChat: (chat: ChatSummary) => void;
};

const NAV: { id: ViewId; label: string; icon: string }[] = [
  { id: "chat", label: "Chat", icon: "chat_bubble" },
  { id: "memory", label: "Memory & Index", icon: "database" },
  { id: "setup", label: "Setup", icon: "settings" },
];

export type SyncState = "starting" | "reading" | "ok" | "offline";

const SYNC: Record<SyncState, { icon: string; label: string; className: string }> = {
  starting: { icon: "hourglass_empty", label: "Starting…", className: "text-on-surface-variant" },
  reading: { icon: "sync", label: "Reading new files…", className: "animate-spin text-secondary" },
  ok: { icon: "check_circle", label: "Up to date", className: "text-secondary" },
  offline: { icon: "error", label: "Offline", className: "text-error" },
};

function shortenHome(path: string) {
  return path.replace(/^\/Users\/[^/]+/, "~");
}

function openFolder(path: string) {
  openPath(path).catch(() => revealItemInDir(path).catch(() => undefined));
}

export function Sidebar({
  view,
  onNavigate,
  documents,
  chunks,
  facts,
  sync,
  syncSkipped,
  syncDir,
  chats,
  onOpenChat,
  onNewChat,
  onDeleteChat,
}: Props) {
  const count = (n: number | null) => (n == null ? "—" : n.toLocaleString());

  return (
    <aside className="fixed left-0 top-0 z-50 flex h-full w-sidebar flex-col border-r border-outline-variant/10 bg-surface-container-low shadow-[1px_0_12px_rgba(0,0,0,0.2)]">
      <div className="mb-4 flex items-center gap-1.5 px-2 pt-6">
        <div className="flex items-center gap-3 px-2">
          <BrandMark className="h-11 w-11" />
          <span className="text-lg font-semibold tracking-tight text-primary">Cogdex</span>
        </div>
      </div>

      <nav className="space-y-1 px-2">
        {NAV.map((item) => {
          const active = view === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onNavigate(item.id)}
              className={`flex w-full items-center gap-4 rounded-lg px-4 py-2 text-left transition-all ${
                active
                  ? "bg-surface-container-highest text-primary"
                  : "text-on-surface-variant hover:bg-surface-container hover:text-on-surface"
              }`}
            >
              <Icon name={item.icon} className="text-lg" />
              <span className="text-sm font-medium">{item.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="mt-6 flex min-h-0 flex-1 flex-col px-2">
        <div className="flex items-center justify-between px-4 pb-2">
          <span className="font-mono text-[11px] font-medium uppercase tracking-widest text-outline">
            Recent
          </span>
          <button
            type="button"
            title="New chat (⌘N)"
            onClick={onNewChat}
            className="rounded-md p-1 text-on-surface-variant transition hover:bg-surface-container hover:text-on-surface"
          >
            <Icon name="edit_square" className="text-[16px]" />
          </button>
        </div>
        <div className="min-h-0 flex-1 space-y-0.5 overflow-y-auto">
          {chats.length === 0 ? (
            <p className="px-4 py-2 text-[11px] leading-relaxed text-on-surface-variant/70">
              Chats you start stay here.
            </p>
          ) : (
            chats.map((chat) => (
              <div
                key={chat.id}
                className={`group relative rounded-lg transition-all ${
                  chat.active && view === "chat"
                    ? "bg-surface-container-highest text-primary"
                    : "text-on-surface-variant hover:bg-surface-container hover:text-on-surface"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onOpenChat(chat.id)}
                  className="w-full py-2 pl-4 pr-9 text-left"
                >
                  <span className="block truncate text-[13px] font-medium">{chat.title}</span>
                </button>
                <button
                  type="button"
                  title="Delete chat"
                  aria-label={`Delete chat: ${chat.title}`}
                  onClick={() => onDeleteChat(chat)}
                  className="absolute right-1.5 top-1/2 flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-md text-on-surface-variant opacity-0 transition hover:bg-error-container/30 hover:text-error focus:opacity-100 group-hover:opacity-100"
                >
                  <Icon name="delete" className="text-[16px]" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="mt-auto border-t border-outline-variant/10 p-4">
        <div className="rounded-xl border border-outline-variant/5 bg-surface-container-lowest p-4 shadow-inner">
          <div className="mb-3 space-y-1 font-mono text-[11px] text-on-surface-variant">
            <div className="flex justify-between">
              <span>Documents</span>
              <span>{count(documents)}</span>
            </div>
            <div className="flex justify-between">
              <span>Chunks</span>
              <span>{count(chunks)}</span>
            </div>
            <div className="flex justify-between">
              <span>Memory</span>
              <span>{count(facts)}</span>
            </div>
          </div>
          <div className="flex items-center justify-between gap-2 border-t border-outline-variant/10 pt-3">
            <div className="flex min-w-0 items-center gap-2">
              <Icon
                name={SYNC[sync].icon}
                className={`text-[18px] ${SYNC[sync].className}`}
              />
              <div className="min-w-0">
                <p className="text-[12px] font-medium text-on-surface">
                  {SYNC[sync].label}
                  {sync === "ok" && syncSkipped > 0 && (
                    <button
                      type="button"
                      onClick={() => onNavigate("memory")}
                      className="ml-1 text-error hover:underline"
                    >
                      · {syncSkipped} not read
                    </button>
                  )}
                </p>
                <p
                  className="truncate text-[10px] text-on-surface-variant"
                  title={syncDir ?? undefined}
                >
                  {syncDir ? `Watching ${shortenHome(syncDir)}` : "Watching your Cogdex folder"}
                </p>
              </div>
            </div>
            {syncDir && (
              <button
                type="button"
                title="Open in Finder"
                aria-label="Open the watched folder in Finder"
                onClick={() => openFolder(syncDir)}
                className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg text-on-surface-variant transition hover:bg-surface-container-high hover:text-on-surface"
              >
                <Icon name="folder_open" className="text-[18px]" />
              </button>
            )}
          </div>
        </div>
      </div>
    </aside>
  );
}
