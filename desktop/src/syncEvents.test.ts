import assert from "node:assert/strict";
import { test } from "node:test";
import { changedPaths, describeSyncEvents, readyToAnnounce } from "./syncEvents.ts";
import type { SyncEvent } from "./types.ts";

function event(id: number, kind: SyncEvent["kind"], name: string, reason?: string): SyncEvent {
  return { id, kind, path: `/sync/${name}`, name, reason, facts_removed: 0, created_at: "" };
}

test("a file that could not be read says why", () => {
  assert.equal(
    describeSyncEvents([event(1, "added", "A.pdf"), event(2, "skipped", "Tax.pdf", "it needs a password")]),
    "Added A · Couldn't read Tax.pdf: it needs a password",
  );
});

test("several unreadable files point at the list", () => {
  assert.equal(
    describeSyncEvents([event(1, "skipped", "A.pdf"), event(2, "skipped", "B.xlsx")]),
    "Couldn't read 2 files. See Documents",
  );
});

test("a skipped file has nothing to review", () => {
  assert.deepEqual(
    [...changedPaths([event(1, "skipped", "A.pdf"), event(2, "updated", "B.pdf")])],
    ["/sync/B.pdf"],
  );
});

test("files read one after another are announced together", () => {
  assert.equal(readyToAnnounce(2, 1, 0), false);
  assert.equal(readyToAnnounce(1, 0, 4_000), false); // the last one just arrived
  assert.equal(readyToAnnounce(0, 1, 8_000), false);
  assert.equal(readyToAnnounce(0, 0, 8_000), true);
  assert.equal(readyToAnnounce(5, 300, 60_000), true); // a long import still says something
});
