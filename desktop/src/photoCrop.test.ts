import assert from "node:assert/strict";
import test from "node:test";

function near(actual: number, expected: number) {
  assert.ok(Math.abs(actual - expected) < 1e-6, `${actual} !~ ${expected}`);
}
import {
  centeredOffset,
  clampOffset,
  displayedSize,
  offsetForZoom,
  sourceSquare,
} from "./photoCrop.ts";

const FRAME = 280;

test("a wide photo starts centered, covering the frame", () => {
  const shown = displayedSize(400, 200, FRAME, 1);
  near(shown.height, FRAME);
  near(shown.width, 560);
  const offset = { x: centeredOffset(shown.width, FRAME), y: centeredOffset(shown.height, FRAME) };
  near(offset.x, -140);
  near(offset.y, 0);
  const source = sourceSquare(400, 200, FRAME, offset, 1);
  near(source.x, 100);
  near(source.y, 0);
  near(source.size, 200);
});

test("dragging cannot uncover the frame", () => {
  const shown = displayedSize(400, 200, FRAME, 1);
  assert.equal(clampOffset(40, shown.width, FRAME), 0);
  assert.equal(clampOffset(-999, shown.width, FRAME), FRAME - shown.width);
});

test("zooming keeps the middle of the frame on the same point", () => {
  const shown = displayedSize(400, 200, FRAME, 1);
  const start = { x: centeredOffset(shown.width, FRAME), y: 0 };
  const zoomed = offsetForZoom(400, 200, FRAME, start, 1, 2);
  const before = sourceSquare(400, 200, FRAME, start, 1);
  const after = sourceSquare(400, 200, FRAME, zoomed, 2);
  const mid = (square: { x: number; size: number }) => square.x + square.size / 2;
  near(mid(after), mid(before));
  near(after.size, before.size / 2);
});
