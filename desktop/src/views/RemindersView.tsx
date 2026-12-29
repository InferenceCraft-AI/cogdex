import { ExpiryTimeline } from "../components/ExpiryTimeline";
import type { ExpiryAlert } from "../types";
import { CARD, PAGE } from "../ui";

export function RemindersView({
  alerts,
  previewing,
  onPreview,
}: {
  alerts: ExpiryAlert[];
  previewing: string | null;
  onPreview: (path: string) => void;
}) {
  return (
    <div className={PAGE}>
      <header>
        <h1 className="text-[28px] font-semibold tracking-tight">Expiry dates</h1>
        <p className="mt-1 max-w-[600px] text-sm text-on-surface-variant">
          Your Mac reminds you 6 months, 3 months, 1 month and 1 week before each date, even when
          Cogdex is closed.
        </p>
      </header>
      {alerts.length ? (
        <ExpiryTimeline alerts={alerts} previewing={previewing} onPreview={onPreview} />
      ) : (
        <p className={`${CARD} p-8 text-center text-sm text-on-surface-variant`}>
          No expiry dates yet. Add a passport, licence or insurance card and its date appears here.
        </p>
      )}
      <p className="text-xs text-on-surface-variant">
        Cogdex reads these dates from your documents and can miss one. Check the original for
        anything important.
      </p>
    </div>
  );
}
