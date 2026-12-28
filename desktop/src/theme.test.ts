import assert from "node:assert/strict";
import { test } from "node:test";
import { parseChoice, resolveTheme } from "./theme.ts";

test("follows the Mac until someone chooses", () => {
  assert.equal(parseChoice(null), "system");
  assert.equal(parseChoice("purple"), "system");
  assert.equal(resolveTheme("system", true), "dark");
  assert.equal(resolveTheme("system", false), "light");
});

test("a choice wins over the Mac's setting", () => {
  assert.equal(resolveTheme(parseChoice("light"), true), "light");
  assert.equal(resolveTheme(parseChoice("dark"), false), "dark");
});
