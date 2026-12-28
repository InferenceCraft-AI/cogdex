import assert from "node:assert/strict";
import { test } from "node:test";
import { docGroup, docTitle, initials, niceDate, plural } from "./labels.ts";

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
