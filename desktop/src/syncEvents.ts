import { docTitle } from "./labels.ts";
import type { SyncEvent } from "./types.ts";

const VERBS: Record<Exclude<SyncEvent["kind"], "skipped">, string> = {
  added: "Added",
  updated: "Updated",
  removed: "Removed",
};

/** "Added Kevin_Passport.pdf · Removed 2 files" for a batch of watcher changes. */
export function describeSyncEvents(events: SyncEvent[]): string {
  // A file added then edited within one poll is just "added"; keep each file's
  // latest change, except that an add stays an add.
  const latest = new Map<string, SyncEvent>();
  for (const event of events) {
    const prior = latest.get(event.path);
    const kind = prior?.kind === "added" && event.kind === "updated" ? "added" : event.kind;
    latest.set(event.path, { ...event, kind });
  }

  const parts: string[] = [];
  for (const kind of ["added", "updated", "removed"] as const) {
    const batch = [...latest.values()].filter((e) => e.kind === kind);
    if (!batch.length) continue;
    let part = `${VERBS[kind]} ${batch.length === 1 ? docTitle(batch[0].name) : `${batch.length} files`}`;
    const facts = batch.reduce((sum, e) => sum + (e.facts_removed ?? 0), 0);
    if (facts) part += ` and ${facts} saved detail${facts === 1 ? "" : "s"}`;
    parts.push(part);
  }
  const skipped = [...latest.values()].filter((e) => e.kind === "skipped");
  if (skipped.length === 1) {
    parts.push(`Couldn't read ${skipped[0].name}: ${skipped[0].reason || "it may be damaged"}`);
  } else if (skipped.length) {
    parts.push(`Couldn't read ${skipped.length} files. See Documents`);
  }
  return parts.join(" · ");
}

/** Paths that now hold new text, which may have produced a passport or card review. */
export function changedPaths(events: SyncEvent[]): Set<string> {
  return new Set(events.filter((e) => e.kind === "added" || e.kind === "updated").map((e) => e.path));
}

const LONGEST_WAIT_MS = 60_000;

/**
 * Whether to announce the changes gathered so far. Three files dropped together are
 * read one after another, so telling right away said "Added 2 files".
 */
export function readyToAnnounce(newEvents: number, stillReading: number, waitedMs: number): boolean {
  return (newEvents === 0 && stillReading === 0) || waitedMs >= LONGEST_WAIT_MS;
}
