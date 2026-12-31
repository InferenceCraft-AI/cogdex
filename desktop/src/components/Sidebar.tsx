import { openOnMac } from "../files";
import { plural, shortenHome } from "../labels";
import type { ChatSummary, ViewId } from "../types";
import { useVibrancy } from "../hooks/useVibrancy";
import { BrandMark } from "./BrandMark";
import { Icon } from "./Icon";
import { ProfileButton } from "./ProfileButton";

type Props = {
  view: ViewId;
  onNavigate: (view: ViewId) => void;
  documents: number | null;
  /** Documents that have expired or soon will. */
  attention: number;
  sync: SyncState;
  /** Files in the watched folder that could not be read. */
  syncSkipped: number;
  syncDir: string | null;
  chats: ChatSummary[];
  onOpenChat: (id: number) => void;
  onNewChat: () => void;
  onDeleteChat: (chat: ChatSummary) => void;
  onToast: (message: string, kind?: "ok" | "bad") => void;
};

const NAV: { id: ViewId; label: string; icon: string }[] = [
  { id: "home", label: "Home", icon: "home" },
  { id: "chat", label: "Ask", icon: "chat_bubble" },
  { id: "documents", label: "Documents", icon: "folder" },
  { id: "people", label: "Saved details", icon: "bookmark" },
  { id: "reminders", label: "Expiry dates", icon: "event" },
];

export type SyncState = "starting" | "setup" | "reading" | "ok" | "offline";

const SYNC: Record<SyncState, { icon: string; className: string }> = {
  starting: { icon: "hourglass_empty", className: "text-on-surface-variant" },
  setup: { icon: "hourglass_empty", className: "text-on-surface-variant" },
  reading: { icon: "sync", className: "animate-spin text-primary" },
  ok: { icon: "check_circle", className: "text-primary" },
  offline: { icon: "error", className: "text-error" },
};

export function Sidebar({
  view,
  onNavigate,
  documents,
  attention,
  sync,
  syncSkipped,
  syncDir,
  chats,
  onOpenChat,
  onNewChat,
  onDeleteChat,
  onToast,
}: Props) {
  useVibrancy();
  const syncLabel = {
    starting: "Getting ready…",
    setup: "Setting up…",
    reading: "Reading new documents…",
    ok: documents ? "Up to date" : "Ready",
    offline: "Not ready yet",
  }[sync];

  return (
    <aside className="fixed left-0 top-0 z-50 flex h-full w-sidebar flex-col border-r border-outline-variant/60 sidebar-material">
      <div className="flex items-center gap-2 px-4 pb-3 pt-4">
        <BrandMark className="h-6 w-6" />
        <span className="text-sm font-semibold tracking-tight">Cogdex</span>
      </div>

      <nav className="space-y-0.5 px-3">
        {NAV.map((item) => {
          const active = view === item.id;
          return (
            <button
              key={item.id}
              type="button"
              aria-current={active ? "page" : undefined}
              onClick={() => onNavigate(item.id)}
              className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-[5px] text-left text-[13px] transition ${
                active
                  ? "bg-on-surface/10 font-semibold text-on-surface"
                  : "text-on-surface hover:bg-on-surface/5"
              }`}
            >
              <Icon name={item.icon} className={`text-[17px]! ${active ? "text-primary" : ""}`} />
              <span className="flex-1">{item.label}</span>
              {item.id === "reminders" && attention > 0 && (
                <span
                  aria-label={`${attention} need attention`}
                  className="rounded-full bg-warn-soft px-2 py-0.5 text-[11px] font-semibold text-warn"
                >
                  {attention}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="mt-6 flex min-h-0 flex-1 flex-col px-3">
        <div className="flex items-center justify-between px-3 pb-1.5">
          <span className="text-xs font-medium text-on-surface-variant">Recent questions</span>
          <button
            type="button"
            title="New chat (⌘N)"
            aria-label="New chat"
            onClick={onNewChat}
            className="flex h-7 w-7 items-center justify-center rounded-md text-on-surface-variant transition hover:bg-surface-container-high hover:text-on-surface"
          >
            <Icon name="edit_square" className="text-[17px]!" />
          </button>
        </div>
        <div className="min-h-0 flex-1 space-y-0.5 overflow-y-auto">
          {chats.length === 0 ? (
            <p className="px-3 py-1 text-xs leading-relaxed text-on-surface-variant">
              Questions you ask appear here.
            </p>
          ) : (
            chats.map((chat) => (
              <div
                key={chat.id}
                className={`group relative rounded-lg transition ${
                  chat.active && view === "chat"
                    ? "bg-surface-container-high"
                    : "hover:bg-surface-container-high"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onOpenChat(chat.id)}
                  className="w-full py-1.5 pl-3 pr-9 text-left"
                >
                  <span className="block truncate text-[13px]">{chat.title}</span>
                </button>
                <button
                  type="button"
                  title="Delete chat"
                  aria-label={`Delete chat: ${chat.title}`}
                  onClick={() => onDeleteChat(chat)}
                  className="absolute right-1.5 top-1/2 flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-md text-on-surface-variant opacity-0 transition hover:text-error focus:opacity-100 group-hover:opacity-100"
                >
                  <Icon name="delete" className="text-[17px]!" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="border-t border-outline-variant/60 p-3">
        <div className="flex items-center gap-2.5 px-3 py-1.5">
          <Icon name={SYNC[sync].icon} className={`text-[17px]! ${SYNC[sync].className}`} />
          <div className="min-w-0 flex-1 text-xs">
            <p>{syncLabel}</p>
            {syncSkipped > 0 && sync !== "offline" && (
              <button
                type="button"
                onClick={() => onNavigate("documents")}
                className="text-error hover:underline"
              >
                {plural(syncSkipped, "file")} couldn’t be read
              </button>
            )}
          </div>
          {syncDir && (
            <button
              type="button"
              title={`Open ${shortenHome(syncDir)} in Finder`}
              aria-label="Open your Cogdex folder in Finder"
              onClick={() => openOnMac(syncDir)}
              className="flex h-7 w-7 items-center justify-center rounded-md text-on-surface-variant transition hover:bg-surface-container-high hover:text-on-surface"
            >
              <Icon name="folder_open" className="text-[17px]!" />
            </button>
          )}
        </div>
        <div className="mt-1 flex items-center gap-1">
          <button
            type="button"
            aria-current={view === "settings" ? "page" : undefined}
            onClick={() => onNavigate("settings")}
            className={`flex flex-1 items-center gap-2.5 rounded-md px-2.5 py-[5px] text-left text-[13px] transition ${
              view === "settings"
                ? "bg-on-surface/10 font-semibold"
                : "hover:bg-on-surface/5"
            }`}
          >
            <Icon name="settings" className={`text-[17px]! ${view === "settings" ? "text-primary" : ""}`} />
            Settings
          </button>
          <ProfileButton onToast={onToast} />
        </div>
      </div>
    </aside>
  );
}
