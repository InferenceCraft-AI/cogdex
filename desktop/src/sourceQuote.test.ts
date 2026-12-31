import assert from "node:assert/strict";
import test from "node:test";
import { sourceQuotes } from "./sourceQuote.ts";

const PASSPORT = {
  source_path: "/docs/Maya_Passport.pdf",
  content: [
    "PASSPORT DETAILS (decoded from the machine-readable zone, check digits verified):",
    "Passport number: A47291836",
    "",
    "UNITED STATES OF AMERICA",
    "Passport No. A47291836",
    "P<USARIVERA<<MAYA<<<<<<<<<<<<<<<<<<<<<<<<<<<",
    "A472918362USA8805029F2703148<<<<<<<<<<<<<<02",
  ].join("\n"),
};

const HEALTH = {
  source_path: "/docs/Health_Insurance_Card.pdf",
  content: "Northstar Health\nMember ID  NSH 448812093\nGroup 77120",
};

test("quotes the scanned line, not the derived summary or machine lines", () => {
  const quotes = sourceQuotes("Maya's passport number is A47291836.", ["Maya_Passport.pdf"], [PASSPORT]);
  assert.deepEqual(quotes, [{ file: "Maya_Passport.pdf", line: "Passport No. A47291836" }]);
});

test("matches an identifier the scan split with a space", () => {
  const quotes = sourceQuotes("Your member ID is NSH448812093.", ["Health_Insurance_Card.pdf"], [HEALTH]);
  assert.deepEqual(quotes, [{ file: "Health_Insurance_Card.pdf", line: "Member ID NSH 448812093" }]);
});

test("ignores documents the answer does not cite", () => {
  assert.deepEqual(sourceQuotes("A47291836", ["Health_Insurance_Card.pdf"], [PASSPORT, HEALTH]), []);
});

test("answers without identifiers get no quote", () => {
  assert.deepEqual(sourceQuotes("It expires on 2027-03-14, in 4 months.", ["Maya_Passport.pdf"], [PASSPORT]), []);
  assert.deepEqual(sourceQuotes("Your blood type is O positive.", ["Maya_Passport.pdf"], [PASSPORT]), []);
});

test("quotes an account number printed in groups", () => {
  const bank = { source_path: "/docs/eStmt.pdf", content: "Page 1\nAccount number: 1234 0000 1111\nCall 800 1" };
  const found = [{ file: "eStmt.pdf", line: "Account number: 1234 0000 1111" }];
  assert.deepEqual(sourceQuotes("The account number is **1234 0000 1111**.", ["eStmt.pdf"], [bank]), found);
  assert.deepEqual(sourceQuotes("It ends on 28 2026.", ["eStmt.pdf"], [bank]), []);
});
