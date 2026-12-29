import { niceDate, timeLeft } from "../labels";
import type { ExpiryAlert } from "../types";
import { CARD } from "../ui";

const PILL: Record<ExpiryAlert["status"], string> = {
  expired: "bg-error-container text-on-error-container",
  soon: "bg-warn-soft text-warn",
  ok: "bg-surface-container-high text-on-surface-variant",
};

type Preview = { previewing: string | null; onPreview: (path: string) => void };

export function ExpiryRow({ alert, previewing, onPreview }: { alert: ExpiryAlert } & Preview) {
  // "Document" says nothing a person does not already know.
  const kind = alert.kind === "Document" ? "" : `${alert.kind} · `;
  return (
    <li>
      <button
        type="button"
        title="Show this document"
        aria-expanded={previewing === alert.path}
        onClick={() => onPreview(alert.path)}
        className={`flex w-full items-center justify-between gap-4 px-5 py-3 text-left ${
          previewing === alert.path ? "bg-primary-soft" : "hover:bg-surface-container-high/60"
        }`}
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
          {timeLeft(alert.days_left)}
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

export function ExpiryTimeline({ alerts, ...preview }: { alerts: ExpiryAlert[] } & Preview) {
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
                <ExpiryRow key={alert.path} alert={alert} {...preview} />
              ))}
            </ul>
          </section>
        ) : null;
      })}
    </div>
  );
}
