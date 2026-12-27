import assert from "node:assert/strict";
import test from "node:test";
import { CHANNEL, SUPPORT_EMAIL, canEmailDiagnostics, diagnosticsMailto } from "./support.ts";

test("keeps the Email button off until an address is set", () => {
  assert.equal(CHANNEL, "beta");
  if (!SUPPORT_EMAIL.includes("@")) {
    assert.equal(canEmailDiagnostics(), false);
  }
});

test("builds a mailto that asks the user to paste", () => {
  const url = diagnosticsMailto("0.1.0");
  assert.match(url, /^mailto:/);
  assert.match(url, /subject=Cogdex%200\.1\.0%20diagnostics/);
  assert.match(url, /Paste%20the%20Cogdex%20diagnostics/);
  assert.doesNotMatch(url, /backend\.log/);
});
