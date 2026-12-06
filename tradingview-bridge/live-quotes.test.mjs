import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import test from "node:test";
import { createLiveQuotes } from "./live-quotes.mjs";

test("shares one upstream subscription and rejects duplicate and older observations", async () => {
  const client = new EventEmitter();
  const source = new EventEmitter();
  let connected = 0;
  let subscriptions = 0;
  let releases = 0;
  let closes = 0;
  client.ready = Promise.resolve();
  client.close = async () => {
    closes++;
  };
  source.close = () => {
    releases++;
  };
  client.createQuoteSession = () => ({
    subscribe: () => {
      subscriptions++;
      return source;
    },
  });
  const stream = createLiveQuotes(() => {
    connected++;
    return client;
  });
  const first = [];
  const second = [];
  const releaseFirst = stream.subscribe(["BINANCE:ALGOUSDT"], (value) =>
    first.push(value),
  );
  const releaseSecond = stream.subscribe(["BINANCE:ALGOUSDT"], (value) =>
    second.push(value),
  );
  await client.ready;
  assert.equal(connected, 1);
  assert.equal(subscriptions, 1);
  source.emit("data", { lp: 0.075 }, { lp: 0.075, lp_time: 100 });
  source.emit("data", { lp: 0.075 }, { lp: 0.075, lp_time: 100 });
  source.emit("data", { lp: 0.076 }, { lp: 0.076, lp_time: 99 });
  source.emit("data", { lp: -1 }, { lp_time: 102 });
  source.emit("data", { lp: 0.0777 }, { lp_time: 101 });
  assert.deepEqual(
    first.map(({ quote }) => quote.lp),
    [0.075, 0.0777],
  );
  assert.deepEqual(second, first);
  releaseFirst();
  assert.equal(releases, 0);
  releaseSecond();
  assert.equal(releases, 1);
  assert.equal(closes, 1);
});

test("restores subscriptions after a disconnect and bounds subscriber capacity", async () => {
  const ready = [];
  let created = 0;
  let first;
  const stream = createLiveQuotes(
    () => {
      const client = new EventEmitter();
      client.ready = Promise.resolve();
      client.close = async () => {};
      client.createQuoteSession = () => ({
        subscribe(symbol) {
          const sub = new EventEmitter();
          sub.close = () => {};
          ready.push(symbol);
          return sub;
        },
      });
      if (++created === 1) first = client;
      return client;
    },
    { maxSymbols: 1, maxClients: 1 },
  );
  const release = stream.subscribe(["BINANCE:ALGOUSDT"], () => {});
  assert.equal(
    stream.subscribe(["BINANCE:BTCUSDT"], () => {}),
    null,
  );
  await first.ready;
  first.emit("close");
  await new Promise((resolve) => setTimeout(resolve, 850));
  assert.equal(created, 2);
  assert.deepEqual(ready, ["BINANCE:ALGOUSDT", "BINANCE:ALGOUSDT"]);
  release();
});
