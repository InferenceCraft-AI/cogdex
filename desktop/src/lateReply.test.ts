import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, onTime } from "./lateReply.ts";

test("a normal reply is passed on as it is", () => {
  assert.deepEqual(onTime({ ready: true }), { ready: true });
  assert.equal(onTime(null), null);
  assert.deepEqual(onTime([1]), [1]);
});

test("a late reply is unwrapped", () => {
  assert.deepEqual(onTime({ late_status: 200, late_body: { ready: true } }), { ready: true });
  assert.equal(onTime({ late_status: 204, late_body: null }), null);
});

test("a late failure keeps its reason and status", () => {
  const failed = (payload: unknown, message: string, status: number) =>
    assert.throws(
      () => onTime(payload),
      (error) => error instanceof ApiError && error.message === message && error.status === status,
    );
  failed({ late_status: 503, late_body: { detail: "The download stopped." } }, "The download stopped.", 503);
  failed({ late_status: 500, late_body: null }, "Something went wrong. Try again.", 500);
});
