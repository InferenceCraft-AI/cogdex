import { openOnMac } from "../files";
import { niceDate } from "../labels";
import type { ExpiryAlert } from "../types";
import { CARD } from "../ui";

/** Same steps as _time_left in expiry.py, so an answer and this screen agree. */
function relative(days: number) {
  if (days === 0) return "Expires today";
  const abs = Math.abs(days);
  const months = Math.round(abs / 30.44);
  const span =
    abs < 45
      ? `${abs} day${abs === 1 ? "" : "s"}`
      : months < 24
        ? `${months} months`
        : `${Math.floor(months / 12)} years`;
  return days < 0 ? `Expired ${span} ago` : `In ${span}`;
}

const PILL: Record<ExpiryAlert["status"], string> = {
  expired: "bg-error-container text-on-error-container",
  soon: "bg-warn-soft text-warn",
  ok: "bg-surface-container-high text-on-surface-variant",
};

export function ExpiryRow({ alert }: { alert: ExpiryAlert }) {
  // "Document" says nothing a person does not already know.
  const kind = alert.kind === "Document" ? "" : `${alert.kind} · `;
  return (
    <li>
      <button
        type="button"
        title="Open this document"
        onClick={() => openOnMac(alert.path)}
        className="flex w-full items-center justify-between gap-4 px-5 py-3 text-left hover:bg-surface-container-high/60"
      >
        <span className="min-w-0">
          <span className="block truncate text-sm font-medium">{alert.name}</span>
          <span className="block text-xs text-on-surface-variant">
            {kind}
            {niceDate(alert.expires_on)}
          </span>
          {alert.note && <span className="mt-0.5 block text-xs text-warn">{alert.note}</span>}
        </span>
        <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-medium ${PILL[alert.status]}`}>
          {relative(alert.days_left)}
        </span>
      </button>
    </li>
  );
}

const GROUPS: { id: ExpiryAlert["status"]; title: string }[] = [
  { id: "soon", title: "In the next six months" },
  { id: "expired", title: "Expired" },
  { id: "ok", title: "Later" },
];

export function ExpiryTimeline({ alerts }: { alerts: ExpiryAlert[] }) {
  return (
    <div className="flex flex-col gap-6">
      {GROUPS.map(({ id, title }) => {
        const items = alerts.filter((item) => item.status === id);
        // Most recently expired first; the rest arrive soonest first.
        if (id === "expired") items.reverse();
        return items.length ? (
          <section key={id}>
            <h2 className="mb-2 text-[15px] font-semibold">{title}</h2>
            <ul className={`${CARD} divide-y divide-outline-variant/50 overflow-hidden`}>
              {items.map((alert) => (
                <ExpiryRow key={alert.path} alert={alert} />
              ))}
            </ul>
          </section>
        ) : null;
      })}
    </div>
  );
}
