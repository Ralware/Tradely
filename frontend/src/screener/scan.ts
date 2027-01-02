import type { Instrument, CandlesResponse } from '../types/api';
import { intervalSecondsFor, reconcileCandles } from '../components/charts/candleReconcile';
import { knownPeriodClose, supportsGapTimeframe } from '../indicators/periods';
import { createSnapshotEngine, settings, type Snapshot } from './snapshot';
import { registry, describe, type Result } from './registry';
import { match, rules, type Query } from './query';
import { attempt, diagnostic, ScanError, type Attempt, type Diagnostic, type Stage } from './diagnostics';
import { compactTimeframe, defaultDaysFor } from '../utils/timeframes';

type Response = CandlesResponse;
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
  if (quality.invalid_observations) throw new ScanError('INVALID_OHLCV', quality.invalid_observations + ' invalid observations');
  if (!Array.isArray(response.candles)) throw new ScanError('INVALID_OHLCV', 'Missing candle array');
  if (response.count != null && response.count !== response.candles.length)
    throw new ScanError('MISSING_CANDLES', 'Incomplete history. Received ' + response.candles.length + ' of ' + response.count + ' candles', true);
  const delay = (response.publication_delay_seconds ?? 0) * 1000;
  const snapshotCandles = response.candles
    .map((c) => {
      const open = Date.parse(c.timestamp);
      const fallback = knownPeriodClose(open / 1000, frame, item.market);
      const close = c.expected_close_at ? Date.parse(c.expected_close_at) : fallback == null ? NaN : fallback * 1000;
      if (!Number.isFinite(open)) throw new ScanError('INVALID_OHLCV', 'Invalid candle open timestamp');
      if (!Number.isFinite(close) || close <= open) throw Error('Unverified candle close');
      return { ...c, expected_close_at: new Date(close).toISOString() };
    })
    .filter((c) => Date.parse(c.expected_close_at) + delay <= asOf);
  let verified = 0;
  if (item.market === 'crypto') {
    for (let i = 1; i < snapshotCandles.length; i++) {
      const previous = snapshotCandles[i - 1];
      const closed = Date.parse(previous.expected_close_at), next = Date.parse(snapshotCandles[i].timestamp);
      if (next === closed) continue;
      const pause = item.exchange === 'BINANCE' && response.verified_breaks?.find(b =>
        b.opened === Date.parse(previous.timestamp) && b.closed === closed && b.next === next);
      if (!pause) throw new ScanError('MISSING_CANDLES',
        'Gap in candle history from ' + previous.expected_close_at + ' to ' + snapshotCandles[i].timestamp, true);
      verified += pause.slots;
    }
  }
  const gaps = (quality.missing_observations ?? 0) + (quality.unavailable_observations ?? 0);
  if (gaps > verified || quality.incomplete_aggregation)
    throw new ScanError('MISSING_CANDLES', 'Incomplete history · ' + (gaps - verified) +
      ' uncovered candles · ' + (quality.incomplete_aggregation ?? 0) + ' incomplete buckets', !quality.unavailable_observations);
  if (item.market !== 'crypto' && (frame === '1wk' || frame === '1mo')) {
    for (let i = 1; i < snapshotCandles.length; i++) {
      const prev = new Date(snapshotCandles[i - 1].timestamp),
        next = new Date(snapshotCandles[i].timestamp);
      const months = (next.getUTCFullYear() - prev.getUTCFullYear()) * 12 + next.getUTCMonth() - prev.getUTCMonth();
      if (frame === '1mo' ? months !== 1 : next.getTime() - prev.getTime() > 10 * 86400000)
        throw new ScanError('MISSING_CANDLES', 'Gap in period history', true);
    }
  }
  const forming = developing ? response.forming_candle : null;
  if (forming && [forming.timestamp, forming.observed_at, forming.provider_observation_at]
    .some(time => time && Date.parse(time) > asOf)) throw Error('Unverified provisional observation time');
  if (
    forming &&
    item.market === 'crypto' &&
    snapshotCandles.length &&
    Date.parse(forming.timestamp) !== Date.parse(snapshotCandles.at(-1)!.expected_close_at)
  )
    throw new ScanError('MISSING_CANDLES', 'Gap before provisional candle', true);
  const data = reconcileCandles({
    snapshotCandles,
    formingCandle: forming,
    market: item.market,
    interval: frame,
    now: asOf / 1000,
  });
  const rejected = data.diagnostics.rejected[0];
  if (rejected) throw new ScanError('INVALID_OHLCV', 'Rejected ' + rejected.source + ' candle · ' + rejected.reason);
  if (!data.candles.length) throw new ScanError('INSUFFICIENT_HISTORY', 'Insufficient verified candles');
  if (data.candles.length > 20000) throw new ScanError('INSUFFICIENT_HISTORY', 'History exceeds the 20,000 bar processing limit');
  return data.candles;
}
export function detail(s: Snapshot, freshness: string, delay: number, evaluatedAt: number,
  identity?: Response['dataset_identity'], days = defaultDaysFor(s.frame)) {
  const last = s.bars[s.index],
    prev = s.bars[s.index - 1];
  return {
    frame: s.frame,
    evaluatedAt, identity, days,
    firstTime: s.bars[0].time,
    count: s.bars.length,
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
    zones: s.activeZones.slice()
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
  config: Query['config'];
  cells: Record<string, Result>;
  data: Detail[];
  issues: string[];
  errors: number;
  elapsed: number;
  diagnostics: Diagnostic[];
  attempted: boolean;
  metrics: Metrics;
};
export interface Job {
  query: Query;
  items: Instrument[];
  cutoff?: number;
  refresh: boolean;
  token: number;
  retryFrames?: Record<string, string[]>;
}
export type Message = { token: number; started?: string; serialization?: number; row?: Row; done?: boolean; error?: string; elapsed?: number };
const cache = new Map<string, { run: ReturnType<typeof createSnapshotEngine>; count: number; at: number; last: Snapshot }>();
// Only reuse an immutable response returned by the market cache when every
// confirmed candle was already eligible at the previous cutoff. A revision,
// a forming bar or an earlier replay instant requires fresh reconciliation.
const verifiedHistory = new WeakMap<Response, { at: number; bars: Snapshot['bars'] }>();
function reconcileSeries(raw: Response, item: Instrument, frame: string, at: number, developing: boolean, cached?: boolean) {
  const prior = cached && !developing && verifiedHistory.get(raw);
  if (prior && at >= prior.at && raw.instrument?.instrument_id === item.instrument_id && raw.interval === frame)
    return prior.bars;
  const bars = history(raw, item, frame, at, developing);
  if (!developing && bars.length === raw.candles.length) verifiedHistory.set(raw, { at, bars });
  return bars;
}
const timings = () => ({ retrieval: 0, lookup: 0, queue: 0, validation: 0, indicator: 0, filter: 0, detail: 0,
  hits: 0, snapshots: 0 });
type Metrics = ReturnType<typeof timings>;

function calculate(item: Instrument, frame: string, q: Query, raw: Response, bars: Snapshot['bars'], metrics: Metrics,
  interactions?: string[]) {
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
  const prior = cache.get(key);
  const run = prior?.run ?? createSnapshotEngine(item, frame, config);
  const snapshot = run(bars, raw.publication_delay_seconds, interactions);
  if (prior?.last === snapshot) metrics.snapshots++;
  cache.delete(key);
  const weight = bars.length + [...snapshot.events.values()].reduce((n, list) => n + list.length, 0) / 2;
  cache.set(key, { run, count: weight, at: now, last: snapshot });
  let size = [...cache.values()].reduce((n, v) => n + v.count, 0);
  for (const [k, v] of cache) {
    if (size <= 260000 && cache.size <= 100) break;
    cache.delete(k);
    size -= v.count;
  }
  return snapshot;
}

export function compute(item: Instrument, frame: string, q: Query, raw: Response, at: number) {
  return calculate(item, frame, q, raw, history(raw, item, frame, at, q.developing), timings());
}

export function requiredBars(q: Query, r: ReturnType<typeof rules>[number], snapshot?: Snapshot) {
  const def = registry.get(r.feature)!;
  const smc = q.config.superview_smc_v1, sq = q.config.superview_squeeze_v1;
  const swing = Number(smc.swingLength) + 1;
  let base = 1;
  switch (def.category) {
    case 'Fair value gaps': base = 3; break;
    case 'Order blocks': base = Math.max(swing, smc.obFilter === 'ATR' ? 200 : 2); break;
    case 'Swing structure': case 'Range': case 'Extremes': case 'Structural candidates': base = swing; break;
    case 'Internal structure': base = /pivot|High|Low/i.test(r.feature) ? 6 : swing; break;
    case 'Equal levels': base = Math.max(200, Number(smc.equalBars) + 1); break;
    case 'SuperTrend': base = Number(smc.stPeriod) + Number(!smc.stWilder); break;
    case 'Momentum': base = 2 * Number(sq.kcLength) - 1; break;
    case 'Squeeze': base = Math.max(Number(sq.bbLength), Number(sq.kcLength) + Number(sq.trueRange)); break;
    case 'Previous periods': base = 2; break;
  }
  if (r.unit === 'ATR' && ['Distance','Width','Midpoint distance'].includes(r.op)) base = Math.max(base, 200);
  if (r.op === 'With OB') base = Math.max(base, swing, smc.obFilter === 'ATR' ? 200 : 2);
  if (r.op === 'With FVG' || def.category === 'Fair value gaps')
    base = Math.max(base, (snapshot?.gapReadyIndex ?? 2) + 1);
  if (snapshot) base = Math.max(base, def.warmup(snapshot));
  return base + (r.op.endsWith('occurrences') || r.feature === 'Relative strength' ? r.lookback - 1
    : ['Exactly', 'Within', 'Changed within', 'Older than'].includes(r.op) ? r.a : r.op === 'Age range' ? r.b
    : r.op === 'Duration range' ? r.b : ['At least', 'At most'].includes(r.op) ? r.a : 0);
}

// Start at the chart window, even for short filters. Allow one extra source
// period for a partially covered first bucket. Readiness comes from SuperView.
export function historyDays(q: Query, frame: string) {
  const seconds = (id: string) => id === '1mo' ? 31 * 86400 : intervalSecondsFor(id) ?? 86400;
  const width = seconds(frame);
  let days = defaultDaysFor(frame);
  const smc = q.config.superview_smc_v1;
  for (const r of rules(q.root)) {
    if (r.frame !== frame) continue;
    const category = registry.get(r.feature)!.category;
    const source = category === 'Fair value gaps' || r.op === 'With FVG' ? smc.timeframe
      : category === 'SuperTrend' ? smc.stFrame : undefined;
    const periods = category === 'SuperTrend' ? Number(smc.stPeriod) + 1 : 3;
    const extra = source && source !== 'Chart timeframe' && source !== frame
      ? (periods + 1) * seconds(String(source)) : 0;
    days = Math.max(days, Math.ceil((requiredBars(q, r) * width + extra) / 86400) + 1);
  }
  return Math.min(days, 3650, Math.floor(20000 * width / 86400));
}

export function listingError(item: Instrument) {
  if (item.instrument_id !== [item.market, item.exchange, item.symbol].join(':') ||
      (item.status && !['active', 'listed'].includes(item.status.toLowerCase())) ||
      item.capabilities?.historical_ohlcv === false || !item.supported_intervals?.length ||
      (item.market === 'crypto' && item.provider_symbol != null && (item.exchange !== 'BINANCE' ||
       item.provider_symbol !== item.symbol || !/^[A-Z0-9]+$/.test(item.symbol))) ||
      (item.asset_type && (item.asset_type === 'crypto') !== (item.market === 'crypto')))
    return new ScanError('UNSUPPORTED_INSTRUMENT', 'Unavailable listing or invalid provider mapping · ' + (item.status ?? item.symbol));
}

export async function scanItem(job: Job, item: Instrument, fetchSeries: (frame: string, info: Attempt) => Promise<Response>,
  at: number | (() => number)): Promise<Row> {
  const start = performance.now(), q = job.query, conditions = rules(q.root);
  const cells: Record<string, Result> = {}, data: Detail[] = [], issues: string[] = [], diagnostics: Diagnostic[] = [];
  const metrics = timings();
  let attempted = false;
  for (const frame of new Set(conditions.map(r => r.frame))) {
    if (job.retryFrames && !job.retryFrames[item.instrument_id]?.includes(frame)) continue;
    const label = compactTimeframe(frame), subset = conditions.filter(r => r.frame === frame);
    const info = attempt(), begin = performance.now();
    let stage: Stage = 'Listing';
    function failed(reason: unknown, rule?: typeof subset[number], minimum?: number) {
      const affected = rule ? [rule] : subset;
      const d = diagnostic(item, frame, stage, reason, info, minimum ?? Math.max(...affected.map(r => requiredBars(q, r))),
        performance.now() - begin, rule?.id);
      diagnostics.push(d);
      issues.push(label + ' · ' + d.message);
      for (const r of affected) cells[r.id] = { ok: null, frame, text: 'Data unavailable · ' + d.message + ' · ' + label };
    }
    try {
      const invalid = listingError(item);
      if (invalid) throw invalid;
      stage = 'Timeframe';
      if (!item.supported_intervals?.includes(frame))
        throw new ScanError('UNSUPPORTED_TIMEFRAME', 'Unsupported interval · ' + label);
      attempted = true;
      stage = 'Retrieval';
      const raw = await fetchSeries(frame, info);
      info.received = raw.candles?.length ?? 0;
      if (!info.cached) info.http = 200;
      if (!job.cutoff && raw.spot_status && raw.spot_status !== 'TRADING') {
        stage = 'Listing';
        throw new ScanError('UNSUPPORTED_INSTRUMENT', 'Binance Spot trading status · ' + raw.spot_status);
      }
      if (raw.is_stale && !job.cutoff) throw new ScanError('STALE_DATA',
        'Stale data · last open ' + (raw.last_candle_at ?? 'unknown') + ' · ' + (raw.warnings?.join(' · ') || 'refresh required'), true);
      stage = 'Validation';
      const evaluatedAt = job.cutoff ?? (typeof at === 'number' ? at : at());
      const t = performance.now(), bars = reconcileSeries(raw, item, frame, evaluatedAt, q.developing, info.cached);
      metrics.validation += performance.now() - t;
      const names = subset.map(r => r.feature).filter(k => / (touch|rejection|sweep|retest|breakout)$/.test(k));
      stage = 'Indicator';
      const before = performance.now();
      const s = calculate(item, frame, q, raw, bars, metrics, [...new Set(names)].sort());
      metrics.indicator += performance.now() - before;
      const measured = performance.now();
      data.push(detail(s, job.cutoff ? 'Historical' : raw.freshness, raw.publication_delay_seconds ?? 0, evaluatedAt, raw.dataset_identity, historyDays(q, frame)));
      metrics.detail += performance.now() - measured;
      if (raw.price_basis_status === 'incomplete') issues.push(label + ' · Price basis incomplete');
      if (q.developing && !raw.forming_candle) issues.push(label + ' · No provisional bar · using latest confirmed');
      if (raw.history_truncated) issues.push(label + ' · Provider history truncated');
      const check = performance.now();
      for (const r of subset) {
        let required: number | undefined;
        try {
          stage = 'Filter';
          const result = registry.get(r.feature)!.evaluate(s, r);
          stage = 'Warm-up';
          required = requiredBars(q, r, s);
          const unsupported = result.text.startsWith('Unsupported') || (r.feature.startsWith('SuperTrend') &&
            !supportsGapTimeframe(String(s.config.superview_smc_v1.stFrame), frame, item.market, item.exchange));
          if (unsupported) throw new ScanError('UNSUPPORTED_TIMEFRAME', result.text);
          if ((registry.get(r.feature)!.category === 'Fair value gaps' || r.op === 'With FVG') && s.gapReadyIndex == null)
            throw new ScanError('INSUFFICIENT_HISTORY', 'Need three completed ' + s.gapFrame + ' source periods');
          // An actual emission proves an existential match even on a newly listed instrument.
          const witnessed = result.ok && result.zone && ['Within','Exactly','Age range'].includes(r.op);
          if (bars.length < required && !witnessed)
            throw new ScanError('INSUFFICIENT_HISTORY', 'Need ' + required + ' candles, received ' + bars.length);
          if (result.ok === null)
            throw new ScanError(/Measurement unavailable|Level unavailable|No confirmed equal level/.test(result.text)
              ? 'CONDITION_UNAVAILABLE' : 'INSUFFICIENT_HISTORY', result.text + ' · ' + r.feature +
              (registry.get(r.feature)!.category === 'Fair value gaps' ? ' · ' + s.gapPeriods + ' source periods' : ''));
          cells[r.id] = result;
        } catch (e) { failed(e, r, required); }
      }
      metrics.filter += performance.now() - check;
    } catch (e) {
      failed(e);
    } finally {
      metrics.hits += Number(!!info.cached);
      metrics.lookup += info.lookup;
      metrics.queue += info.queued;
      metrics.retrieval += info.retrieval;
    }
  }
  return { ...match(q, cells), cells, item, data, config: settings(q.config), issues, diagnostics, attempted, metrics,
    errors: diagnostics.length, elapsed: performance.now() - start };
}


export function retryTargets(rows: Row[], only?: string) {
  return Object.fromEntries(rows.flatMap(row => {
    const id = row.item.instrument_id;
    if (only && id !== only) return [];
    const frames = [...new Set(row.diagnostics.filter(d => d.recoverable).map(d => d.frame))];
    return frames.length ? [[id, frames]] : [];
  })) as Record<string, string[]>;
}

export function replaceFrames(q: Query, prior: Row, next: Row, frames: string[]): Row {
  const cells = { ...prior.cells, ...next.cells };
  // A retry of a single rule can fail to fetch the frame. Keep successful readings from that frame.
  const failed = new Set(next.diagnostics.filter(d => !d.condition).map(d => d.frame));
  for (const [id, cell] of Object.entries(prior.cells)) {
    if (cell.ok !== null && cells[id].ok === null && failed.has(cell.frame)) cells[id] = cell;
  }
  const diagnostics = [...prior.diagnostics.filter(d => !frames.includes(d.frame)), ...next.diagnostics];
  const data = [...prior.data.filter(d => !next.data.some(n => n.frame === d.frame)), ...next.data];
  const order = rules(q.root).map(r => r.frame);
  data.sort((a, b) => order.indexOf(a.frame) - order.indexOf(b.frame));
  const issues = [...prior.issues.filter(x => !frames.some(f => x.startsWith(compactTimeframe(f) + ' · '))), ...next.issues];
  return { ...next, ...match(q, cells), data, diagnostics, issues, cells, errors: diagnostics.length,
    attempted: prior.attempted || next.attempted };
}

export function stoppedRow(item: Instrument, q: Query, attempted: boolean, reason?: string): Row {
  const error = reason ? new ScanError('UNKNOWN_ERROR', reason, true) : new ScanError('CANCELLED', 'Cancelled');
  const conditions = rules(q.root);
  const diagnostics = [...new Set(conditions.map(r => r.frame))].map(frame =>
    diagnostic(item, frame, 'Worker', error, attempt(), 0, 0));
  const cells = Object.fromEntries(conditions.map(r => [r.id, { ok: null, frame: r.frame, text: error.message }]));
  return { ...match(q, cells), data: [], cells, item, config: q.config, diagnostics, attempted,
    errors: reason ? diagnostics.length : 0, elapsed: 0, issues: [error.message], metrics: timings() };
}
