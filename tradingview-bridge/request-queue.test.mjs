import assert from "node:assert/strict";
import test from "node:test";
import { createRequestQueue } from "./request-queue.mjs";

test("rejects work above the admission limit and drains in order", async () => {
  const submit = createRequestQueue({ concurrency: 1, maxWaiting: 2, waitMs: 1000 });
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const order = [];
  const running = submit(() => gate);
  const first = submit(() => order.push(1));
  const second = submit(() => order.push(2));
  await assert.rejects(submit(() => order.push(3)), { code: "QUEUE_FULL", status: 503 });
  release();
  await Promise.all([running, first, second]);
  assert.deepEqual(order, [1, 2]);
});

test("expires queued work and reclaims the slot after an upstream failure", async () => {
  const submit = createRequestQueue({ concurrency: 1, maxWaiting: 1, waitMs: 10 });
  let fail;
  const gate = new Promise((_, reject) => { fail = reject; });
  const running = assert.rejects(submit(() => gate), /upstream failure/);
  await assert.rejects(submit(() => assert.fail("expired job ran")), { code: "QUEUE_TIMEOUT" });
  const replacement = submit(() => "recovered");
  fail(new Error("upstream failure"));
  await running;
  assert.equal(await replacement, "recovered");
});
