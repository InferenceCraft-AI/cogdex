import type { ExpiryAlert } from "../types";

function relative(days: number) {
  if (days === 0) return "Expires today";
  const abs = Math.abs(days);
  const span =
    abs < 45
      ? `${abs} day${abs === 1 ? "" : "s"}`
      : abs < 548
        ? `${Math.round(abs / 30.4)} months`
        : `${Math.round(abs / 365.25)} years`;
  return days < 0 ? `Expired ${span} ago` : `In ${span}`;
}

function formatDate(iso: string) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

const GROUPS: { id: ExpiryAlert["status"] | "empty"; title: string; hint: string }[] = [
  { id: "expired", title: "Expired", hint: "Too late to use these as they stand" },
  { id: "soon", title: "Renew now", hint: "Within six months — the passport travel rule" },
  { id: "ok", title: "Later", hint: "On file, not urgent yet" },
];

const DOT: Record<ExpiryAlert["status"], string> = {
  expired: "bg-error",
  soon: "bg-amber-400",
  ok: "bg-secondary",
};

const PILL: Record<ExpiryAlert["status"], string> = {
  expired: "bg-error-container/30 text-error",
  soon: "bg-amber-300/10 text-amber-300",
  ok: "bg-surface-container-highest text-on-surface-variant",
};

type Props = {
  alerts: ExpiryAlert[];
  compact?: boolean;
};

export function ExpiryTimeline({ alerts, compact }: Props) {
  const grouped = {
    expired: alerts.filter((item) => item.status === "expired"),
    soon: alerts.filter((item) => item.status === "soon"),
    ok: alerts.filter((item) => item.status === "ok"),
  };

  if (!alerts.length) {
    return (
      <p className="px-4 py-6 text-sm text-on-surface-variant">
        No expiry dates found in your indexed documents yet.
      </p>
    );
  }

  return (
    <div className={compact ? "px-3 py-2" : "px-1 py-2"}>
      {GROUPS.map((group) => {
        const items = grouped[group.id as ExpiryAlert["status"]];
        if (!items.length) return null;
        return (
          <section key={group.id} className="mb-4 last:mb-0">
            <div className="mb-2 px-1">
              <div className="text-xs font-semibold uppercase tracking-wider text-on-surface-variant">
                {group.title}
              </div>
              {!compact && (
                <div className="text-[11px] text-on-surface-variant/80">{group.hint}</div>
              )}
            </div>
            <ol className="relative ml-3 border-l border-outline-variant/20">
              {items.map((alert) => (
                <li key={alert.path} className="relative py-2 pl-5 pr-1">
                  <span
                    className={`absolute -left-[5px] top-4 h-2.5 w-2.5 rounded-full ${DOT[alert.status]}`}
                  />
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="truncate text-sm text-on-surface">{alert.name}</div>
                      <div className="text-xs text-on-surface-variant">
                        {alert.kind} · {formatDate(alert.expires_on)}
                      </div>
                      {alert.note && (
                        <div className="mt-1 text-[11px] leading-snug text-amber-200/90">
                          {alert.note}
                        </div>
                      )}
                    </div>
                    <span
                      className={`flex-shrink-0 rounded-full px-2.5 py-1 text-[11px] font-medium ${PILL[alert.status]}`}
                    >
                      {relative(alert.days_left)}
                    </span>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        );
      })}
    </div>
  );
}
