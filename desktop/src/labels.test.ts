import assert from "node:assert/strict";
import { test } from "node:test";
import { addedDate, docGroup, docTitle, initials, isInside, niceDate, parentFolder, plural, sentence } from "./labels.ts";

test("file names become words", () => {
  assert.equal(docTitle("106_Drivers_Licence_Leo.pdf"), "Drivers Licence Leo");
  assert.equal(docTitle("MayaRivera_Passport.pdf"), "Maya Rivera Passport");
  assert.equal(docTitle("4417 Renters Insurance.pdf"), "Renters Insurance");
});

test("a year is kept, and a name that is only numbers is left alone", () => {
  assert.equal(docTitle("2025_Tax_Return.pdf"), "2025 Tax Return");
  assert.equal(docTitle("4471.pdf"), "4471");
});

test("documents are grouped by what they are", () => {
  assert.equal(docGroup("Maya_Passport.pdf").id, "identity");
  assert.equal(docGroup("Health_Insurance_Card.txt").id, "insurance");
  assert.equal(docGroup("Sam_W2.txt").id, "money");
  assert.equal(docGroup("Lakeview_Water_Bill.txt").id, "home");
  assert.equal(docGroup("Holiday.jpg").id, "other");
});

test("small text helpers", () => {
  assert.equal(initials("Maya Elena Rivera"), "MR");
  assert.equal(niceDate("O positive"), "O positive");
  assert.equal(plural(1, "document"), "1 document");
  assert.equal(plural(2, "document"), "2 documents");
});

test("the folder picker opens beside the current folder, not inside it", () => {
  assert.equal(parentFolder("/Users/sam/Documents/Cogdex_Sync"), "/Users/sam/Documents");
  assert.equal(parentFolder("/Users/sam/Documents/Cogdex_Sync/"), "/Users/sam/Documents");
  assert.equal(parentFolder("/Volumes"), "/");
});

test("choosing the folder that holds the current one is noticed", () => {
  assert.ok(isInside("/Users/sam/Documents/Cogdex_Sync", "/Users/sam/Documents"));
  assert.ok(isInside("/Users/sam/Documents/Cogdex_Sync", "/Users/sam/Documents/"));
  assert.ok(!isInside("/Users/sam/Documents", "/Users/sam/Documents"));
  assert.ok(!isInside("/Users/sam/Documents 2/Papers", "/Users/sam/Documents"));
  assert.ok(!isInside("/Users/sam/Documents", "/Users/sam/Documents/Cogdex_Sync"));
});

test("a document added in the evening shows today, not tomorrow", () => {
  const zone = process.env.TZ;
  try {
    process.env.TZ = "America/Chicago";
    assert.equal(addedDate("2026-12-29 02:09:36"), niceDate("2026-12-28"));
    assert.equal(addedDate("2026-12-29 06:00:00"), niceDate("2026-12-29"));
    process.env.TZ = "Asia/Kolkata";
    assert.equal(addedDate("2026-12-28 20:00:00"), niceDate("2026-12-29"));
  } finally {
    if (zone === undefined) delete process.env.TZ;
    else process.env.TZ = zone;
  }
});

test("an approval notice has an end date, and other details keep their names", () => {
  assert.equal(sentence("date of expiry", "Approval notice"), "End date");
  assert.equal(sentence("receipt number", "Approval notice"), "Receipt number");
  assert.equal(sentence("approval notice date of expiry"), "Approval notice end date");
  assert.equal(sentence("approval notice start date"), "Approval notice start date");
  assert.equal(sentence("date of expiry", "Visa"), "Date of expiry");
  assert.equal(sentence("member id"), "Member ID");
});
