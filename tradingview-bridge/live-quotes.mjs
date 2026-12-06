export function createLiveQuotes(
  connect,
  { maxSymbols = 256, maxClients = 32 } = {},
) {
  const consumers = new Set();
  const subscriptions = new Map();
  const latest = new Map();
  let client;
  let session;
  let retry;
  let attempts = 0;

  function synchronize() {
    const wanted = new Set(
      [...consumers].flatMap((consumer) => [...consumer.symbols]),
    );
    for (const [symbol, subscription] of subscriptions) {
      if (wanted.has(symbol)) continue;
      subscription.close();
      subscriptions.delete(symbol);
      latest.delete(symbol);
    }
    if (!wanted.size) {
      clearTimeout(retry);
      retry = undefined;
      const previous = client;
      client = session = undefined;
      if (previous) void previous.close();
      attempts = 0;
      return;
    }
    if (!client && !retry) {
      const current = connect();
      client = current;
      current.on("close", () => {
        if (client !== current) return;
        client = session = undefined;
        subscriptions.clear();
        latest.clear();
        const delay = Math.min(30_000, 500 * 2 ** Math.min(attempts++, 6));
        retry = setTimeout(
          () => {
            retry = undefined;
            synchronize();
          },
          delay + Math.random() * 250,
        );
        retry.unref();
      });
      void current.ready
        .then(() => {
          if (client !== current) return;
          session = current.createQuoteSession();
          synchronize();
        })
        .catch(() => current.close());
    }
    if (!session) return;
    for (const symbol of wanted) {
      if (subscriptions.has(symbol)) continue;
      const sub = session.subscribe(symbol);
      subscriptions.set(symbol, sub);
      sub.on("data", (quote, changes) => {
        if (client === undefined || subscriptions.get(symbol) !== sub) return;
        // Only packets that carry an observation timestamp advance a price.
        const timestamp = Number(changes.lp_time);
        const price = Number(quote.lp);
        if (
          !(timestamp > 0) ||
          !Number.isFinite(timestamp) ||
          !(price > 0) ||
          !Number.isFinite(price)
        )
          return;
        const previous = latest.get(symbol);
        if (
          previous &&
          (timestamp < previous.lp_time ||
            (timestamp === previous.lp_time &&
              price === previous.lp &&
              quote.delay === previous.delay &&
              quote.update_mode === previous.update_mode))
        )
          return;
        const observation = { ...quote, lp: price, lp_time: timestamp };
        attempts = 0;
        latest.set(symbol, observation);
        for (const consumer of consumers) {
          if (consumer.symbols.has(symbol))
            consumer.publish({ symbol, quote: observation });
        }
      });
    }
  }

  return {
    subscribe(symbols, publish) {
      const combined = new Set([
        ...symbols,
        ...[...consumers].flatMap((consumer) => [...consumer.symbols]),
      ]);
      if (consumers.size >= maxClients || combined.size > maxSymbols)
        return null;
      const consumer = { symbols: new Set(symbols), publish };
      consumers.add(consumer);
      for (const symbol of consumer.symbols) {
        if (latest.has(symbol)) publish({ symbol, quote: latest.get(symbol) });
      }
      synchronize();
      return () => {
        consumers.delete(consumer);
        synchronize();
      };
    },
  };
}
