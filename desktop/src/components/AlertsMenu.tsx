import { useEffect, useRef, useState } from "react";
import { fetchAlerts } from "../api";
import type { ExpiryAlert } from "../types";
import { ExpiryTimeline } from "./ExpiryTimeline";
import { Icon } from "./Icon";

type Props = {
  /** Changes whenever the index may have changed; empty until the backend is up. */
  refreshKey: string;
};

export function AlertsMenu({ refreshKey }: Props) {
  const [open, setOpen] = useState(false);
  const [alerts, setAlerts] = useState<ExpiryAlert[] | null>(null);
  const [attention, setAttention] = useState(0);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!refreshKey) return;
    fetchAlerts()
      .then((data) => {
        setAlerts(data.alerts);
        setAttention(data.attention);
      })
      .catch(() => setAlerts(null));
  }, [refreshKey, open]);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        title={attention ? `${attention} document(s) need attention` : "Expiry timeline"}
        onClick={() => setOpen((value) => !value)}
        className={`relative flex h-10 w-10 items-center justify-center rounded-full transition hover:bg-surface-container-high hover:text-on-surface ${
          open ? "bg-surface-container-high text-on-surface" : "text-on-surface-variant"
        }`}
      >
        <Icon name="notifications" filled={attention > 0} />
        {attention > 0 && (
          <span className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-amber-400 px-1 text-[10px] font-semibold text-black">
            {attention}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 top-12 z-50 w-[420px] overflow-hidden rounded-2xl border border-outline-variant/20 bg-surface-container shadow-2xl">
          <div className="border-b border-outline-variant/10 px-4 py-3">
            <div className="text-sm font-semibold text-on-surface">Expiry timeline</div>
            <div className="text-xs text-on-surface-variant">
              Dates read from your indexed documents. Passports warn at six months.
            </div>
          </div>

          <div className="max-h-[400px] overflow-y-auto">
            {alerts === null && (
              <p className="px-4 py-6 text-sm text-on-surface-variant">Couldn't load alerts.</p>
            )}
            {alerts && <ExpiryTimeline alerts={alerts} compact />}
          </div>

          <div className="border-t border-outline-variant/10 bg-surface-container-low px-4 py-3 text-xs text-on-surface-variant">
            You'll get a Mac notification 6 months, 3 months, 1 month and 1 week before
            each date — including when Cogdex is closed.
          </div>
        </div>
      )}
    </div>
  );
}
