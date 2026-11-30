export class BridgeError extends Error {
  constructor(status, code, message, details) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function createRequestQueue({ concurrency, maxWaiting, waitMs, reservedSlots = 0 }) {
  let active = 0;
  let activeNormal = 0;
  const waiting = [];
  const normalLimit = Math.max(1, concurrency - reservedSlots);
  const canStart = (urgent) => active < concurrency && (urgent || activeNormal < normalLimit);

  function drain() {
    while (active < concurrency) {
      let index = waiting.findIndex((entry) => entry.urgent);
      if (index < 0 && canStart(false) && waiting.length) index = 0;
      if (index < 0) return;
      waiting.splice(index, 1)[0].start();
    }
  }

  const submit = (operation, { urgent = false, signal } = {}) => new Promise((resolve, reject) => {
    const closed = () => new BridgeError(499, "CLIENT_CLOSED", "The client disconnected");
    if (signal?.aborted) {
      reject(closed());
      return;
    }
    const run = () => {
      active += 1;
      if (!urgent) activeNormal += 1;
      Promise.resolve().then(operation).then(resolve, reject).finally(() => {
        active -= 1;
        if (!urgent) activeNormal -= 1;
        drain();
      });
    };
    if (canStart(urgent)) {
      run();
      return;
    }
    if (waiting.length >= maxWaiting) {
      reject(new BridgeError(503, "QUEUE_FULL", "TradingView bridge is busy. Retry shortly."));
      return;
    }
    function cleanup() {
      clearTimeout(deadline);
      signal?.removeEventListener("abort", abort);
    }
    function remove(error) {
      const index = waiting.indexOf(entry);
      if (index < 0) return;
      waiting.splice(index, 1);
      cleanup();
      reject(error);
    }
    function abort() { remove(closed()); }
    const entry = { urgent, start: () => { cleanup(); run(); } };
    const deadline = setTimeout(() => remove(
      new BridgeError(503, "QUEUE_TIMEOUT", "Timed out waiting for a TradingView request slot."),
    ), waitMs);
    waiting.push(entry);
    signal?.addEventListener("abort", abort, { once: true });
  });
  submit.stats = () => ({ active, waiting: waiting.length, normal_capacity: normalLimit });
  return submit;
}
