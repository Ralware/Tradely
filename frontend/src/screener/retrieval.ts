import { ApiError } from '../services/api';
import { marketService } from '../services/marketService';
import type { CandlesResponse, Instrument } from '../types/api';
import { periodKey } from '../indicators/periods';
import { classify, ScanError, type Attempt } from './diagnostics';
import { historyDays, type Job } from './scan';

const sleep = (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms));

export class ProviderQueue {
  private next = 0;
  private blocked = 0;
  constructor(private spacing: number) {}

  async request(load: (retry: boolean) => Promise<CandlesResponse>, info: Attempt) {
    for (let n = 0; ; n++) {
      const queued = performance.now();
      // Recheck after waiting. Another lane may have just received Retry-After.
      for (;;) {
        const wait = Math.max(this.next, this.blocked) - Date.now();
        if (wait <= 0) break;
        if (wait > 30000) throw new ScanError('RATE_LIMITED',
          'Provider cooldown until ' + new Date(this.blocked).toISOString(), true);
        await sleep(Math.ceil(wait));
      }
      this.next = Date.now() + this.spacing;
      info.queued += performance.now() - queued;
      info.lastAttempt = Date.now();
      info.retries = n;
      info.http = undefined;
      info.received = 0;
      const start = performance.now();
      try {
        const data = await load(n > 0);
        info.http = 200;
        info.received = data.candles?.length ?? 0;
        if (data.is_stale && data.warnings?.some(w => /rate limit|cooling down|too many requests/i.test(w))) {
          // Cached history can accompany an upstream throttle in an HTTP 200 response.
          this.blocked = Math.max(this.blocked, Date.now() + 60000);
          throw new ScanError('RATE_LIMITED', data.warnings.join(' · '), true);
        }
        if (data.count != null && data.count !== info.received)
          throw new ScanError('MISSING_CANDLES', 'Incomplete history · received ' + info.received + ' of ' + data.count, true);
        return data;
      } catch (error) {
        const failure = classify(error, 'Retrieval');
        const after = error instanceof ApiError ? error.retryAfterSeconds : undefined;
        const delay = Math.max((after ?? 0) * 1000, 500 * 2 ** n + Math.random() * 250);
        if (failure.category === 'RATE_LIMITED' || after != null)
          this.blocked = Math.max(this.blocked, Date.now() + delay);
        if (!failure.recoverable || n >= 2 || delay > 30000 || this.blocked - Date.now() > 30000) throw error;
        if (this.blocked <= Date.now()) this.next = Math.max(this.next, Date.now() + delay);
      } finally {
        info.retrieval += performance.now() - start;
      }
    }
  }
}

const queues = { Binance: new ProviderQueue(200), Yahoo: new ProviderQueue(500) };

export function retrieve(job: Job, item: Instrument, interval: string, info: Attempt) {
  const started = performance.now();
  const query = { instrumentId: item.instrument_id, interval, days: historyDays(job.query, interval),
    endAt: job.cutoff ? new Date(job.cutoff).toISOString() : undefined,
    refreshLatest: !job.cutoff && (job.refresh || job.query.developing) };
  const cached = !job.refresh && !job.query.developing && marketService.recentCandles(query, 60000);
  info.lookup += performance.now() - started;
  if (cached && (!cached.is_stale || cached.spot_status === 'BREAK' || job.cutoff)) {
    const now = Date.now() / 1000, last = cached.candles.at(-1);
    const current = item.market === 'crypto' && last &&
      Date.parse(last.expected_close_at ?? '') / 1000 >= periodKey(now, interval, '1m', 'crypto');
    if (job.cutoff || current || cached.spot_status === 'BREAK') {
      info.cached = true;
      return Promise.resolve(cached);
    }
  }
  const queue = queues[item.market === 'crypto' ? 'Binance' : 'Yahoo'];
  return queue.request(retry => marketService.getCandles(query, undefined, {
    force: true, timeoutMs: 30000, incremental: !retry,
  }), info);
}
