import { afterEach, expect, it, vi } from 'vitest';
import { ApiError } from '../services/api';
import { mergeRevision } from '../services/marketService';
import { researchIndicators } from '../indicators/researchRegistry';
import type { Instrument, CandlesResponse } from '../types/api';
import { attempt, classify, statistics } from './diagnostics';
import { ProviderQueue } from './retrieval';
import { registry } from './registry';
import { query, rule, group } from './query';
import { history, historyDays, replaceFrames, requiredBars, retryTargets, scanItem, stoppedRow } from './scan';

const item: Instrument = {
  instrument_id: 'crypto:BINANCE:BTCUSDT', symbol: 'BTCUSDT', provider_symbol: 'BTCUSDT',
  name: 'Bitcoin', asset_type: 'crypto', currency: 'USDT', market: 'crypto',
  provider: 'binance', exchange: 'BINANCE', supported_intervals: ['1d', '4h'],
};
const epoch = Date.UTC(2023, 0, 1), at = Date.UTC(2026, 0, 1);
function sample(frame = '1d', count = 75) {
  const time = (i: number) => new Date(epoch + i * (frame === '1d' ? 24 : 4) * 3600000).toISOString();
  return {
    instrument: item, interval: frame, market: item.market, exchange: item.exchange, count,
    dataset_identity: { provider_id: 'binance', provider_symbol: 'BTCUSDT', adjustment_mode: 'none',
      session_policy: 'utc', aggregation_version: 'v1', dataset_revision: 7,
      action_basis_revision: 0, price_basis_status: 'verified' },
    candles: Array.from({ length: count }, (_, i) => ({
      timestamp: time(i), expected_close_at: time(i+1), open: 5, high: 9, low: 1, close: 4, volume: 2,
    })),
  } as CandlesResponse;
}
const daily = rule('Bullish FVG', '1d', 'Absent'), h4 = rule('Bullish FVG', '4h', 'Absent');
const q = query(daily, h4), job = { query: q, refresh: false, token: 1, items: [item] };
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

it('honors a provider cooldown across lanes, retries a timeout and bounds network retries', async () => {
  vi.useFakeTimers();
  const queue = new ProviderQueue(5), a = attempt(), b = attempt();
  const calls: number[] = [], start = Date.now();
  const load = vi.fn(async () => {
    calls.push(Date.now() - start);
    if (calls.length === 1) throw new ApiError('Slow down', 429, undefined, undefined, 3);
    if (calls.length === 2) throw new ApiError('timeout', 504);
    return sample();
  });
  const result = Promise.all([queue.request(load, a), queue.request(load, b)]);
  await vi.runAllTimersAsync();
  await result;
  expect(calls[1]).toBeGreaterThanOrEqual(3000);
  expect(a.retries + b.retries).toBe(2);
  const offline = vi.fn(async () => { throw new ApiError('offline'); });
  const rejected = expect(queue.request(offline, a)).rejects.toThrow('offline');
  await vi.runAllTimersAsync();
  await rejected;
  expect(offline).toHaveBeenCalledTimes(3);
});

it('retries a truncated response with full history but never retries unsupported symbols', async () => {
  vi.useFakeTimers();
  const queue = new ProviderQueue(0), info = attempt();
  const loading = queue.request(async retry => retry ? sample() : { ...sample(), count: 77 }, info);
  await vi.runAllTimersAsync();
  expect((await loading).candles).toHaveLength(75);
  expect(info.retries).toBe(1);
  const unsupported = vi.fn(async () => { throw new ApiError('Unsupported symbol', 422); });
  await expect(queue.request(unsupported, attempt())).rejects.toThrow();
  expect(unsupported).toHaveBeenCalledOnce();
  expect(classify(new ApiError('timeout', 0, 'REQUEST_TIMEOUT'), 'Retrieval').category).toBe('REQUEST_TIMEOUT');
  expect(classify(new ApiError('offline'), 'Retrieval').category).toBe('NETWORK_ERROR');
  expect(classify(new ApiError('Forbidden https://test/?key=secret token abc', 403), 'Retrieval').message)
    .not.toMatch(/test|secret|abc/);
});

it('keeps unknown logic and retries only the failed timeframe, preserving successful results', async () => {
  const load = async (frame: string) => {
    if (frame === '4h') throw new ApiError('Rate limit reached', 429);
    return sample();
  };
  const first = await scanItem(job, item, load, at);
  expect(first.diagnostics[0]).toMatchObject({ frame: '4h', category: 'RATE_LIMITED', http: 429, stage: 'Retrieval' });
  expect(first.pass).toBe(false);
  const either = await scanItem({ ...job, query: query(group('OR', daily, h4)) }, item, load, at);
  expect(either.pass).toBe(true);
  expect((await scanItem({ ...job, query: query(group('NOT', h4)) }, item, load, at)).pass).toBe(false);
  const retryFrames = retryTargets([first]);
  expect(retryFrames).toEqual({ [item.instrument_id]: ['4h'] });
  const retry = vi.fn(async (frame: string) => sample(frame));
  const next = await scanItem({ ...job, retryFrames }, item, retry, at);
  expect(retry).toHaveBeenCalledOnce();
  const merged = replaceFrames(q, first, next, ['4h']);
  expect(merged.cells[daily.id]).toBe(first.cells[daily.id]);
  expect(merged.data.map(d => d.frame)).toEqual(['1d', '4h']);
  expect(merged.pass).toBe(true);
  expect(retryTargets([merged])).toEqual({});
  const skipped = await scanItem(job, { ...item, provider_symbol: 'ETHUSDT' }, load, at);
  const failed = await scanItem(job, item, async () => sample('1d', 1), at);
  expect(skipped.attempted).toBe(false);
  expect(statistics([first, merged, skipped, failed, stoppedRow(item, q, true)], 5)).toMatchObject({
    attempted: 4, evaluated: 1, partial: 1, matched: 1, nonMatches: 0,
    skipped: 1, cancelled: 1, failed: 1, coverage: 20, unavailable: 4,
  });
});

it('rejects missing candles, malformed OHLC and insufficient history without manufacturing absence', async () => {
  const raw = sample();
  raw.candles.splice(3, 1);
  raw.count--;
  expect(() => history(raw, item, '1d', at)).toThrow('Gap');
  raw.verified_breaks = [{ opened: epoch + 2 * 86400000, closed: epoch + 3 * 86400000, next: epoch + 4 * 86400000, slots: 1 }];
  expect(history(raw, item, '1d', at)).toHaveLength(74);
  raw.candles[4].high = 2;
  expect(() => history(raw, item, '1d', at)).toThrow('Rejected');
  const event = rule('Bullish FVG', '1d', 'Within', 5);
  expect(requiredBars(q, event)).toBe(8);
  const short = await scanItem({ ...job, query: query(event) }, item, async () => sample('1d', 7), at);
  expect(short.diagnostics[0]).toMatchObject({ category: 'INSUFFICIENT_HISTORY', required: 8, received: 7 });
  expect(short.cells[event.id].ok).toBeNull();
});

it('isolates indicator and filter exceptions and reuses an unchanged snapshot across filters', async () => {
  const config = structuredClone(q.config);
  config.superview_smc_v1.swingLength = 87;
  const changed = { ...job, query: { ...q, config } };
  const create = vi.spyOn(researchIndicators.superview_smc_v1, 'createSmc');
  create.mockImplementationOnce(() => { throw Error('Study exception'); });
  const broken = await scanItem(changed, item, async f => sample(f), at);
  expect(broken.diagnostics[0]).toMatchObject({ category: 'INDICATOR_EXECUTION_ERROR', message: 'Study exception' });
  expect(broken.eligible).toBe(1);
  const extra = rule('Bearish FVG', '1d', 'Absent');
  vi.spyOn(registry.get(extra.feature)!, 'evaluate').mockImplementationOnce(() => { throw Error('Filter exception'); });
  const filters = { ...job, query: { ...query(daily, extra), config } };
  const row = await scanItem(filters, item, async f => sample(f), at);
  expect(row.diagnostics[0]).toMatchObject({ category: 'FILTER_EVALUATION_ERROR', condition: extra.id });
  expect(row.eligible).toBe(1);
  const reused = await scanItem({ ...filters, query: { ...query(extra), config } }, item, async f => sample(f), at);
  expect(reused.metrics.snapshots).toBe(1);
  expect(create).toHaveBeenCalledTimes(3);
});

it('merges revisions including corrections and rejects incompatible or incomplete windows', () => {
  const base = sample(), full = sample('1d', 76);
  const delta = { ...full, delta_from: 7,
    dataset_identity: { ...full.dataset_identity!, dataset_revision: 8 },
    verified_available: { first: full.candles[0].timestamp, last: full.candles[75].timestamp, count: 76 },
    candles: [{ ...full.candles[0], close: 7 }, full.candles[75]] };
  const updated = mergeRevision(base, delta);
  expect(updated?.candles).toHaveLength(76);
  expect(updated?.candles[0].close).toBe(7);
  expect(base.candles[0].close).toBe(4);
  expect(mergeRevision(base, { ...delta, candles: [] })).toBeUndefined();
  expect(mergeRevision(base, { ...delta, delta_from: 6 })).toBeUndefined();
  expect(mergeRevision(base, { ...delta, dataset_identity: { ...delta.dataset_identity, action_basis_revision: 2 } }))
    .toBeUndefined();
});

it('extends a short chart window and waits for three complete higher-timeframe periods', async () => {
  const high = query(h4);
  high.config.superview_smc_v1.timeframe = '1d';
  const pending = await scanItem({ ...job, query: high }, item, async () => sample('4h', 17), at);
  expect(pending.diagnostics[0]).toMatchObject({ category: 'INSUFFICIENT_HISTORY' });
  const ready = await scanItem({ ...job, query: high }, item, async () => sample('4h', 18), at);
  expect(ready.pass).toBe(true);
  const long = rule('Bullish FVG', '15m', 'Max occurrences', 2);
  long.lookback = 4000;
  expect(historyDays(query(long), '15m')).toBeGreaterThan(41);
  expect(historyDays(query(daily), '1d')).toBe(3650);
});

it('rejects a throttled cached response and never sends another request during a long cooldown', async () => {
  const provider = new ProviderQueue(0);
  const stale = vi.fn(async () => ({ ...sample(), is_stale: true, warnings: ['Rate limit in effect'] }));
  await expect(provider.request(stale, attempt())).rejects.toMatchObject({ category: 'RATE_LIMITED' });
  await expect(provider.request(stale, attempt())).rejects.toMatchObject({ category: 'RATE_LIMITED' });
  expect(stale).toHaveBeenCalledOnce();
});
