import assert from "node:assert/strict";
import { test } from "node:test";
import { bellItems, isNew } from "./bell.ts";
import type { ExpiryAlert, Review, SkippedFile } from "./types.ts";

const alert = (name: string, days_left: number, note = ""): ExpiryAlert => ({
  path: `/sync/${name}.pdf`, name, kind: "Insurance", expires_on: "2027-01-15", days_left, note,
  status: days_left < 0 ? "expired" : days_left <= 180 ? "soon" : "ok",
});
const review = (id: number) => ({ id, path: `/sync/${id}.pdf` }) as Review;
const skipped = (name: string, reason: string): SkippedFile => ({
  path: `/sync/${name}`, name, reason, created_at: "",
});
const list = (alerts: ExpiryAlert[], reviews: Review[] = [], files: SkippedFile[] = []) =>
  bellItems({ alerts, reviews, skipped: files });
const seenAll = (items: ReturnType<typeof bellItems>) => new Set(items.flatMap((i) => i.keys));

test("lists only dates a reminder is due for", () => {
  const items = list([alert("Old Visa", -31), alert("Card", -3), alert("Car", 18), alert("Lease", 0), alert("Far", 181)]);
  assert.deepEqual(items.map((i) => i.title), [
    "Card expired 3 days ago",
    "Car expires in 18 days",
    "Lease expires today",
  ]);
});

test("a date is new again at the next reminder, not every day", () => {
  const seen = seenAll(list([alert("Car", 18)]));
  assert.equal(isNew(list([alert("Car", 17)])[0], seen), false);
  assert.equal(isNew(list([alert("Car", 7)])[0], seen), true);
});

test("checking one document does not make the others new", () => {
  const seen = seenAll(list([], [review(1), review(2)]));
  assert.equal(isNew(list([], [review(1)])[0], seen), false);
  assert.equal(isNew(list([], [review(1), review(3)])[0], seen), true);
});

test("a file that fails for another reason is new", () => {
  const seen = seenAll(list([], [], [skipped("Tax.pdf", "it needs a password")]));
  assert.equal(isNew(list([], [], [skipped("Tax.pdf", "it needs a password")])[0], seen), false);
  assert.equal(isNew(list([], [], [skipped("Tax.pdf", "it is damaged")])[0], seen), true);
});

test("what is remembered does not name any file", () => {
  const keys = [...seenAll(list([alert("Maya Passport", 5)], [], [skipped("Tax.pdf", "x")]))].join();
  assert.doesNotMatch(keys, /Maya|Tax|sync/);
});
