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

test("reserves a slot for quotes while history is queued", async () => {
  const submit = createRequestQueue({ concurrency: 2, maxWaiting: 2, waitMs: 1000, reservedSlots: 1 });
  let release;
  const historyGate = new Promise((resolve) => { release = resolve; });
  const runningHistory = submit(() => historyGate);
  const pendingHistory = submit(() => "history");
  assert.deepEqual(submit.stats(), { active: 1, waiting: 1, normal_capacity: 1 });
  assert.equal(await submit(() => "quote", { urgent: true }), "quote");
  assert.equal(submit.stats().waiting, 1);
  release();
  await runningHistory;
  assert.equal(await pendingHistory, "history");
});

test("removes a disconnected client from the wait queue", async () => {
  const submit = createRequestQueue({ concurrency: 1, maxWaiting: 1, waitMs: 1000 });
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const running = submit(() => gate);
  const caller = new AbortController();
  const cancelled = submit(() => assert.fail("disconnected job was started"), { signal: caller.signal });
  caller.abort();
  await assert.rejects(cancelled, { code: "CLIENT_CLOSED" });
  const remaining = submit(() => "other client");
  release();
  await running;
  assert.equal(await remaining, "other client");
});
