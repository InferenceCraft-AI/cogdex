import assert from "node:assert/strict";
import { test } from "node:test";
import { keepMasks } from "./masks.ts";

test("a masked number keeps its shape and bold text stays bold", () => {
  assert.equal(keepMasks("***-**-2291"), "•••-••-2291");
  assert.equal(keepMasks("Card ****4419."), "Card ••••4419.");
  assert.equal(keepMasks("It is **2291** and **28 May 2027**."), "It is **2291** and **28 May 2027**.");
});
