export class BridgeError extends Error {
  constructor(status, code, message, details) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function createRequestQueue({ concurrency, maxWaiting, waitMs }) {
  let active = 0;
  const waiting = [];

  return (operation) => new Promise((resolve, reject) => {
    const run = () => {
      active += 1;
      Promise.resolve().then(operation).then(resolve, reject).finally(() => {
        active -= 1;
        waiting.shift()?.start();
      });
    };
    if (active < concurrency) {
      run();
      return;
    }
    if (waiting.length >= maxWaiting) {
      reject(new BridgeError(503, "QUEUE_FULL", "TradingView bridge is busy. Retry shortly."));
      return;
    }
    const entry = { start: () => { clearTimeout(deadline); run(); } };
    const deadline = setTimeout(() => {
      waiting.splice(waiting.indexOf(entry), 1);
      reject(new BridgeError(503, "QUEUE_TIMEOUT", "Timed out waiting for a TradingView request slot."));
    }, waitMs);
    waiting.push(entry);
  });
}
