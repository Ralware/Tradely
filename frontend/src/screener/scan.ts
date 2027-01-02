import type { Instrument, CandlesResponse } from '../types/api';
import { reconcileCandles } from '../components/charts/candleReconcile';
import { knownPeriodClose } from '../indicators/periods';
import { createSnapshotEngine, settings, type Snapshot } from './snapshot';
import { registry, describe, type Result } from './registry';
import { match, rules, type Query } from './query';
import { compactTimeframe } from '../utils/timeframes';

type Response = CandlesResponse & {
  coverage_quality?: Record<string, number>;
  publication_delay_seconds?: number;
  price_basis_status?: string;
};
export function history(response: Response, item: Instrument, frame: string, asOf: number, developing = false) {
  if (
    response.instrument?.instrument_id !== item.instrument_id ||
    response.interval !== frame ||
    response.market !== item.market ||
    response.exchange !== item.exchange ||
    response.last_candle_confirmed === false ||
    response.price_basis_status === 'pending'
  )
    throw Error('Unverified dataset');
  const quality = response.coverage_quality ?? {};
  if (
    quality.missing_observations ||
    quality.unavailable_observations ||
    quality.invalid_observations ||
    quality.incomplete_aggregation
  )
    throw Error('Incomplete history');
  const delay = (response.publication_delay_seconds ?? 0) * 1000;
  const snapshotCandles = response.candles
    .map((c) => {
      const open = Date.parse(c.timestamp);
      const fallback = knownPeriodClose(open / 1000, frame, item.market);
      const close = c.expected_close_at ? Date.parse(c.expected_close_at) : fallback == null ? NaN : fallback * 1000;
      if (!Number.isFinite(close) || close <= open) throw Error('Unverified candle close');
      return { ...c, expected_close_at: new Date(close).toISOString() };
    })
    .filter((c) => Date.parse(c.expected_close_at) + delay <= asOf);
  if (
    item.market === 'crypto' &&
    snapshotCandles.some(
      (b, i) => i && Date.parse(b.timestamp) !== Date.parse(snapshotCandles[i - 1].expected_close_at)
    )
  )
    throw Error('Gap in candle history');
  if (item.market !== 'crypto' && (frame === '1wk' || frame === '1mo')) {
    for (let i = 1; i < snapshotCandles.length; i++) {
      const prev = new Date(snapshotCandles[i - 1].timestamp),
        next = new Date(snapshotCandles[i].timestamp);
      const months = (next.getUTCFullYear() - prev.getUTCFullYear()) * 12 + next.getUTCMonth() - prev.getUTCMonth();
      if (frame === '1mo' ? months !== 1 : next.getTime() - prev.getTime() > 10 * 86400000)
        throw Error('Gap in period history');
    }
  }
  const forming = developing ? response.forming_candle : null;
  if (
    forming &&
    item.market === 'crypto' &&
    snapshotCandles.length &&
    Date.parse(forming.timestamp) !== Date.parse(snapshotCandles.at(-1)!.expected_close_at)
  )
    throw Error('Gap before provisional candle');
  const data = reconcileCandles({
    snapshotCandles,
    formingCandle: forming,
    market: item.market,
    interval: frame,
    now: asOf / 1000,
  });
  if (data.diagnostics.rejected.length || !data.candles.length) throw Error('Insufficient verified candles');
  if (data.candles.length > 20000) throw Error('History exceeds 20,000 bars');
  return data.candles;
}
export function detail(s: Snapshot, freshness: string, delay = 0) {
  const last = s.bars[s.index],
    prev = s.bars[s.index - 1];
  return {
    frame: s.frame,
    source: s.gapFrame,
    price: s.price,
    volume: last.volume,
    change: prev?.close ? 100 * (s.price / prev.close - 1) : null,
    time: last.status === 'forming' ? last.timestamp : last.expected_close_at!,
    status: last.status,
    freshness,
    delay,
    bars: s.bars.slice(-60),
    momentum: s.momentum.slice(-60).map((p) => p.momentum),
    levels: [s.support[0], s.resistance[0]].map((z) => (z ? z.type + ' · ' + describe(s, z).text : 'Unavailable')),
    zones: s.zones
      .filter((z) => z.invalid == null)
      .sort((a, b) => (describe(s, a).distance ?? Infinity) - (describe(s, b).distance ?? Infinity))
      .slice(0, 8),
    events: [...s.events.values()]
      .flatMap((e) => e.slice(-12))
      .sort((a, b) => b.index - a.index)
      .slice(0, 18),
    structure: [...s.events]
      .filter(([k]) => /CHoCH| BOS/.test(k))
      .flatMap(([, e]) => e.slice(-1))
      .sort((a, b) => b.index - a.index)
      .slice(0, 4),
  };
}
export type Detail = ReturnType<typeof detail>;
export type Row = ReturnType<typeof match> & {
  item: Instrument;
  cells: Record<string, Result>;
  data: Detail[];
  issues: string[];
  errors: number;
  elapsed: number;
};
export interface Job {
  query: Query;
  items: Instrument[];
  cutoff?: number;
  refresh: boolean;
  token: number;
}
export type Message = { token: number; row?: Row; done?: boolean; error?: string; elapsed?: number };
const cache = new Map<string, { run: ReturnType<typeof createSnapshotEngine>; count: number; at: number }>();
export function compute(item: Instrument, frame: string, q: Query, raw: Response, at: number) {
  const bars = history(raw, item, frame, at, q.developing);
  const config = settings(q.config);
  const key = JSON.stringify([
    item.instrument_id,
    frame,
    config,
    q.developing,
    raw.dataset_identity?.action_basis_revision,
    raw.adjustment_status,
  ]);
  const now = Date.now();
  for (const [k, v] of cache) if (now - v.at > 300000) cache.delete(k);
  const run = cache.get(key)?.run ?? createSnapshotEngine(item, frame, config, q.developing);
  const snapshot = run(bars, raw.publication_delay_seconds);
  cache.delete(key);
  cache.set(key, { run, count: bars.length, at: now });
  let size = [...cache.values()].reduce((n, v) => n + v.count, 0);
  for (const [k, v] of cache) {
    if (size <= 45000 && cache.size <= 80) break;
    cache.delete(k);
    size -= v.count;
  }
  return snapshot;
}
export async function scanItem(
  job: Job,
  item: Instrument,
  fetchSeries: (frame: string) => Promise<Response>,
  at: number
): Promise<Row> {
  const start = performance.now(),
    q = job.query,
    conditions = rules(q.root),
    cells: Record<string, Result> = {},
    data: Detail[] = [],
    issues: string[] = [];
  let errors = 0;
  for (const frame of new Set(conditions.map((r) => r.frame))) {
    const label = compactTimeframe(frame),
      subset = conditions.filter((r) => r.frame === frame);
    let error = '';
    if (!item.supported_intervals?.includes(frame)) error = 'Unsupported interval';
    else
      try {
        const raw = await fetchSeries(frame);
        if (raw.is_stale && !job.cutoff) throw Error('Stale data');
        const s = compute(item, frame, q, raw, at);
        const delay = raw.publication_delay_seconds ?? 0;
        data.push(detail(s, job.cutoff ? 'Historical' : raw.freshness, delay));
        if (raw.price_basis_status === 'incomplete') issues.push(label + ' · Price basis incomplete');
        if (q.developing && !raw.forming_candle) issues.push(label + ' · No provisional bar · using latest confirmed');
        if (raw.history_truncated) issues.push(label + ' · Provider history truncated');
        for (const r of subset) {
          const d = registry.get(r.feature)!.evaluate(s, r);
          cells[r.id] = d;
        }
      } catch (e) {
        errors++;
        error =
          e instanceof Error && /^(Gap|Incomplete|Insufficient|Unverified|Stale|History exceeds)/.test(e.message)
            ? e.message
            : 'Data unavailable';
      }
    if (error) {
      issues.push(label + ' · ' + error);
      for (const r of subset) cells[r.id] = { ok: null, frame, text: error + ' · ' + label };
    }
  }
  return { ...match(q, cells), cells, item, data, issues, errors, elapsed: performance.now() - start };
}
