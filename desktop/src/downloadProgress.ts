import type { DownloadProgress } from "./types";

/** Seconds without a new byte before the download counts as waiting. */
const STALLED_AFTER = 15;

export type Sample = { at: number; step: string; received: number };

function size(bytes: number): string {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;
}

function timeLeft(seconds: number): string {
  if (seconds < 60) return "less than a minute left";
  const minutes = Math.round(seconds / 60);
  if (minutes < 90) return `about ${minutes} ${minutes === 1 ? "minute" : "minutes"} left`;
  return `about ${Math.round(minutes / 60)} hours left`;
}

/**
 * What the bar says. `first` is the oldest recent reading of the same download,
 * used to work out the speed. A null percent means the size is not known yet.
 */
export function describeDownload(
  download: DownloadProgress,
  first: Sample | null,
  now: number,
): { percent: number | null; detail: string } {
  const { received, total, idle_seconds } = download;
  const percent = total ? Math.min(100, Math.floor((received / total) * 100)) : null;
  if (total && received >= total) return { percent, detail: "Finishing…" };
  const amount = total
    ? `${size(received)} of ${size(total)}`
    : received
      ? `${size(received)} so far`
      : "Starting…";
  if (idle_seconds >= STALLED_AFTER) return { percent, detail: `${amount} · Waiting for internet…` };

  const seconds = first ? (now - first.at) / 1000 : 0;
  const gained = first ? received - first.received : 0;
  // A few seconds of readings first, so the estimate does not leap about.
  if (!total || seconds < 5 || gained <= 0) return { percent, detail: amount };
  return { percent, detail: `${amount} · ${timeLeft((total - received) / (gained / seconds))}` };
}
