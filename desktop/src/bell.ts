import { docTitle, plural, timeLeft } from "./labels.ts";
import type { ExpiryAlert, Review, SkippedFile } from "./types.ts";

export type BellItem = {
  kind: "expiry" | "reviews" | "skipped";
  title: string;
  detail: string;
  /** What has to be seen before this counts as read. New arrivals add new ones. */
  keys: string[];
};

// Same steps as MILESTONES and STALE_AFTER_DAYS in notify/ticker.py, so the bell
// holds the reminders the Mac sent, even where its notifications are turned off.
const MILESTONES = [0, 7, 30, 90, 180];
const STALE_AFTER_DAYS = 30;

/** Short stand-in for a path, so no file name is kept outside the library. */
function mark(text: string): string {
  let hash = 5381;
  for (let i = 0; i < text.length; i++) hash = ((hash * 33) ^ text.charCodeAt(i)) >>> 0;
  return hash.toString(36);
}

export function bellItems(library: {
  alerts: ExpiryAlert[];
  reviews: Review[];
  skipped: SkippedFile[];
}): BellItem[] {
  const { alerts, reviews, skipped } = library;
  const items: BellItem[] = [];
  for (const alert of alerts) {
    if (alert.days_left < -STALE_AFTER_DAYS) continue;
    const milestone = MILESTONES.find((days) => alert.days_left <= days);
    if (milestone === undefined) continue;
    const when = timeLeft(alert.days_left);
    items.push({
      kind: "expiry",
      title: `${alert.name} ${when.startsWith("In ") ? `expires ${when.replace("In", "in")}` : when.toLowerCase()}`,
      detail: alert.note || "Plan the renewal now.",
      keys: [`e${mark(`${alert.path}|${alert.expires_on}`)}-${milestone}`],
    });
  }
  if (reviews.length) {
    items.push({
      kind: "reviews",
      title: `Check the details from ${plural(reviews.length, "document")}`,
      detail: "Save them once they look right.",
      keys: reviews.map((review) => `r${review.id}`),
    });
  }
  if (skipped.length) {
    items.push({
      kind: "skipped",
      title:
        skipped.length === 1
          ? `Couldn’t read ${docTitle(skipped[0].name)}`
          : `Couldn’t read ${plural(skipped.length, "file")}`,
      detail: "See why in Documents.",
      keys: skipped.map((file) => `s${mark(`${file.path}|${file.reason}`)}`),
    });
  }
  return items;
}

export function isNew(item: BellItem, seen: ReadonlySet<string>): boolean {
  return item.keys.some((key) => !seen.has(key));
}

const KEY = "cogdex.bellSeen";

export function loadSeen(): Set<string> {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return new Set(Array.isArray(saved) ? saved.map(String) : []);
  } catch {
    return new Set();
  }
}

/** Everything listed now has been seen. Anything no longer listed is dropped. */
export function saveSeen(items: BellItem[]): Set<string> {
  const keys = items.flatMap((item) => item.keys);
  localStorage.setItem(KEY, JSON.stringify(keys));
  return new Set(keys);
}

export function clearSeen() {
  localStorage.removeItem(KEY);
}
