import { AlertsMenu } from "./AlertsMenu";
import { Icon } from "./Icon";
import { ProfileButton } from "./ProfileButton";
import type { ConnState } from "../types";

type Props = {
  conn: ConnState;
  connLabel: string;
  alertsKey: string;
  pendingReviews?: number;
  /** Other screens have their own heading, so they show the status only when it isn't ready. */
  showTitle?: boolean;
  showNewChat?: boolean;
  onNewChat?: () => void;
  onRefresh?: () => void;
  onOpenReviews?: () => void;
  onToast?: (message: string, kind?: "ok" | "bad") => void;
};

export function Topbar({
  conn,
  connLabel,
  alertsKey,
  pendingReviews = 0,
  showTitle,
  showNewChat,
  onNewChat,
  onRefresh,
  onOpenReviews,
  onToast,
}: Props) {
  const badgeClass =
    conn === "ok"
      ? "border-secondary/20 bg-secondary-container/20 text-secondary"
      : conn === "bad"
        ? "border-error/30 bg-error-container/30 text-error"
        : "border-outline-variant/20 bg-surface-container-high text-on-surface-variant";

  return (
    <header className="fixed left-sidebar right-0 top-0 z-40 flex h-16 items-center justify-between border-b border-outline-variant/5 bg-surface/80 px-6 backdrop-blur-2xl">
      <div className="flex items-center gap-4">
        {showTitle && (
          <span className="text-lg font-semibold text-on-surface">Private to this Mac</span>
        )}
        {(showTitle || conn !== "ok") && (
          <span
            className={`rounded-full border px-2 py-1 font-mono text-[11px] font-medium uppercase tracking-wider ${badgeClass}`}
          >
            {connLabel}
          </span>
        )}
      </div>
      <div className="flex items-center gap-2">
        {showNewChat && (
          <button
            type="button"
            title="New chat (⌘N)"
            onClick={onNewChat}
            className="mr-1 flex h-9 items-center gap-1.5 rounded-full border border-outline-variant/20 bg-surface-container-high px-4 text-sm font-medium text-on-surface transition hover:border-outline-variant/40 hover:bg-surface-variant"
          >
            <Icon name="edit_square" className="text-[18px]" />
            New chat
          </button>
        )}
        <button
          type="button"
          title="Refresh"
          onClick={onRefresh}
          className="flex h-10 w-10 items-center justify-center rounded-full text-on-surface-variant transition hover:bg-surface-container-high hover:text-on-surface"
        >
          <Icon name="refresh" />
        </button>
        {pendingReviews > 0 && (
          <button
            type="button"
            title={`${pendingReviews} document(s) need confirmation`}
            onClick={onOpenReviews}
            className="relative flex h-10 w-10 items-center justify-center rounded-full text-on-surface-variant transition hover:bg-surface-container-high hover:text-on-surface"
          >
            <Icon name="fact_check" />
            <span className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-semibold text-on-primary">
              {pendingReviews}
            </span>
          </button>
        )}
        <AlertsMenu refreshKey={alertsKey} />
        <ProfileButton onToast={onToast ?? (() => undefined)} />
      </div>
    </header>
  );
}
