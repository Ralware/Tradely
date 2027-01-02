import { validate, rules } from './query';
import { scanItem, type Job, type Message } from './scan';
import { marketService } from '../services/marketService';
import { ApiError } from '../services/api';
import { defaultDaysFor } from '../utils/timeframes';

const send = (message: Message) => self.postMessage(message);
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const next = new Map<string, number>();
async function execute(job: Job) {
  const { token, items, query, cutoff } = job;
  validate(query);
  const start = performance.now(),
    at = cutoff ?? Date.now();
  if (!Number.isFinite(at) || at > Date.now() || (cutoff !== undefined && query.developing))
    throw Error('Use a past time with confirmed candles');
  if (items.length * rules(query.root).length > 2000000) throw Error('Narrow the universe or use fewer conditions');
  let cursor = 0;
  async function consume() {
    while (cursor < items.length) {
      const item = items[cursor++];
      if (item.instrument_id !== [item.market, item.exchange, item.symbol].join(':')) throw Error('Invalid listing');
      const row = await scanItem(
        job,
        item,
        async (interval) => {
          const provider = item.market === 'crypto' ? 'Binance' : 'Yahoo';
          for (let attempt = 0; ; attempt++) {
            const due = Math.max(Date.now(), next.get(provider) ?? 0);
            next.set(provider, due + (provider === 'Binance' ? 200 : 500));
            await wait(due - Date.now());
            try {
              return await marketService.getCandles({
                instrumentId: item.instrument_id,
                interval,
                days: defaultDaysFor(interval),
                endAt: cutoff ? new Date(cutoff).toISOString() : undefined,
                refreshLatest: !cutoff && (job.refresh || query.developing),
              });
            } catch (e) {
              if (!(e instanceof ApiError) || attempt > 0 || (e.status > 0 && e.status < 500 && e.status !== 429))
                throw e;
              next.set(provider, Math.max(next.get(provider) ?? 0, Date.now() + (e.retryAfterSeconds ?? 2) * 1000));
            }
          }
        },
        at
      );
      send({ row, token });
    }
  }
  await Promise.all(Array.from({ length: 3 }, consume));
  send({ token, done: true, elapsed: performance.now() - start });
}
self.onmessage = ({ data }: MessageEvent<Job>) => {
  void execute(data).catch((e) => send({ token: data.token, error: e instanceof Error ? e.message : 'Scan failed' }));
};
