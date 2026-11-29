import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createInterface } from "node:readline";
import test from "node:test";
import { fileURLToPath } from "node:url";

test("starts on loopback and handles requests without an upstream connection", { timeout: 8000 }, async (t) => {
  const child = spawn(process.execPath, [fileURLToPath(new URL("./server.mjs", import.meta.url))], {
    env: { ...process.env, TRADINGVIEW_BRIDGE_HOST: "127.0.0.1", TRADINGVIEW_BRIDGE_PORT: "0" },
    stdio: ["ignore", "pipe", "pipe"],
  });
  const closed = once(child, "close");
  t.after(async () => {
    child.kill("SIGTERM");
    await closed;
  });

  const lines = createInterface({ input: child.stdout });
  const [line] = await once(lines, "line", { signal: AbortSignal.timeout(5000) });
  const port = / port (\d+)$/.exec(line)?.[1];
  assert.ok(port, line);
  const base = `http://127.0.0.1:${port}`;
  const health = await fetch(`${base}/health`);
  assert.equal(health.status, 200);
  assert.equal((await health.json()).service, "tradely-tradingview-bridge");
  const invalid = await fetch(`${base}/quotes`);
  assert.equal(invalid.status, 400);
  assert.equal((await invalid.json()).error.code, "INVALID_SYMBOL");
  const mutation = await fetch(`${base}/health`, { method: "POST" });
  assert.equal(mutation.status, 405);
});
