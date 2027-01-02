import { expect, it } from 'vitest';
import type { Instrument, CandlesResponse, Candle } from '../types/api';
import { registry, comparisons, selections, numeric, type Result } from './registry';
import { query, group, rule, duplicate, examples, validate, match, rules } from './query';
import { compute, history, scanItem } from './scan';
import { distance, overlap } from './snapshot';
import { intervalSecondsFor } from '../components/charts/candleReconcile';

const item = {
  instrument_id: 'crypto:TEST:X',
  exchange: 'TEST',
  market: 'crypto',
  symbol: 'X',
  supported_intervals: ['1d', '4h', '1h', '15m', '1wk', '1mo'],
} as Instrument;
const start = Date.UTC(2024, 0, 1);
function series(frame: string, n: number, offset = 0): CandlesResponse {
  const width = 1000 * (intervalSecondsFor(frame) ?? 86400);
  const time = (i: number) => new Date(frame === '1mo' ? Date.UTC(2024, i, 1) : start + i * width).toISOString();
  const candles: Candle[] = Array.from({ length: n }, (_, i) => {
    const v = 200 + Math.cos(i / 17) * 20 + Math.sin(i / 3) * 5 + offset;
    return {
      timestamp: time(i),
      expected_close_at: time(i + 1),
      open: v,
      close: v + 1,
      low: v - 1,
      high: v + 2,
      volume: 20,
    };
  });
  return {
    instrument: item,
    interval: frame,
    market: item.market,
    exchange: item.exchange,
    candles,
  } as CandlesResponse;
}
function sample(frame: string, n: number) {
  const raw = series(frame, n + 3);
  raw.candles.forEach((c, i) => {
    const v = i === 0 ? 98 : i === 1 ? 110 : 123;
    Object.assign(c, { open: v, close: v + 1, high: i === 1 ? 124 : v + 2, low: v - 3 });
  });
  return raw;
}
const q = query(rule('Bullish FVG'));
q.config.superview_smc_v1.auto = false;
const instant = Date.UTC(2030, 0, 1);
it('computes candle ages and origin versus confirmation on each timeframe', async () => {
  const conditions = ['1d', '4h', '15m', '1wk', '1mo'].map((f) => rule('Bullish FVG', f));
  const ages = [3, 0, 1, 4, 5];
  const row = await scanItem(
    { query: { ...q, root: group('AND', ...conditions) }, token: 1, items: [item], refresh: false },
    item,
    async (f) => sample(f, ages[conditions.findIndex((r) => r.frame === f)]),
    instant
  );
  expect(row.pass).toBe(true);
  expect(conditions.map((c) => row.cells[c.id].age)).toEqual(ages);
  expect(row.cells[conditions[0].id].text).toBe('Formed 3 candles ago · 1D');
  const raw = sample('1d', 3),
    end = Date.parse(raw.candles[2].expected_close_at!);
  expect(compute(item, '1d', q, raw, end - 1).zones).toHaveLength(0);
  expect(compute(item, '1d', q, raw, end).zones).toHaveLength(1);
  expect(history({ ...raw, publication_delay_seconds: 60 }, item, '1d', end).length).toBe(2);
  raw.candles.splice(3, 1);
  expect(() => history(raw, item, '1d', instant)).toThrow('Gap');
  const equity = { ...item, market: 'global', exchange: 'NYSE' } as Instrument;
  const trading = { ...raw, instrument: equity, market: equity.market, exchange: equity.exchange };
  expect(compute(equity, '1d', q, trading, instant).index).toBe(4);
});
it('evaluates the requested four frames independently and shares a series between duplicates', async () => {
  const nodes = [
    rule('Bullish FVG'),
    rule('Support', '4h', 'Distance', 1),
    rule('positiveRising', '1h'),
    rule('Swing Bullish CHoCH', '15m', 'Within', 3),
  ];
  const request = query(...nodes, duplicate(nodes[0]));
  const calls: string[] = [];
  const row = await scanItem(
    { query: request, items: [item], token: 0, refresh: true },
    item,
    async (f) => {
      calls.push(f);
      return series(f, 321);
    },
    instant
  );
  expect(calls).toEqual(['1d', '4h', '1h', '15m']);
  expect(row.errors).toBe(0);
  expect(Object.keys(row.cells)).toHaveLength(5);
  expect(nodes.map((n) => row.cells[n.id].frame)).toEqual(calls);
});
it('applies Kleene logic to nested expressions, optional weights, required gates and disabled rules', () => {
  const a = rule('Swing bullish trend'),
    b = rule('Active Bullish FVG', '4h', 'Distance'),
    c = rule('Active swing Bullish OB', '4h', 'Distance'),
    d = rule('Positive momentum', '1h'),
    e = rule('Resistance', '4h', 'Distance', 0.5);
  const req = query(a, group('OR', b, c), d, group('NOT', e));
  const cells: Record<string, Result> = Object.fromEntries(
    rules(req.root).map((r) => [r.id, { ok: r !== e && r !== c, frame: r.frame, text: '' }])
  );
  expect(match(validate(req), cells).pass).toBe(true);
  cells[e.id].ok = null;
  expect(match(req, cells).pass).toBe(false);
  e.enabled = false;
  expect(match(req, cells).pass).toBe(true);
  a.required = true;
  b.weight = 3;
  req.mode = 'Weighted';
  req.threshold = 80;
  expect(match(req, cells)).toMatchObject({ pass: true, score: 80, unavailable: 0 });
  req.mode = 'Partial count';
  req.threshold = 3;
  expect(match(req, cells).pass).toBe(false);
  req.mode = 'Partial %';
  req.threshold = 60;
  expect(match(req, cells).pass).toBe(true);
  cells[a.id].ok = null;
  expect(match(req, cells).pass).toBe(false);
  c.id = b.id;
  expect(() => validate(req)).toThrow();
  for (const prop of [{ a: Infinity }, { frame: 'junk' }, { weight: 0 }, { op: 'code' }, { feature: 'bad' }])
    expect(() => validate(query({ ...rule('HH'), ...prop }))).toThrow();
  for (const example of Object.values(examples())) expect(validate(example)).toBe(example);
});
it('evaluates every declared operator and produces finite structured output', () => {
  const snap = compute(item, '1d', q, series('1d', 620), instant);
  let count = 0;
  for (const def of registry.values()) {
    for (const op of def.ops) {
      for (const cmp of numeric(op) ? comparisons : (['≥'] as const)) {
        const r = rule(def.key, '1d', op);
        r.compare = cmp;
        validate(query(r));
        const result = def.evaluate(snap, r);
        expect(result.text).toContain('1D');
        expect(result.text).not.toMatch(/NaN|Infinity|undefined/);
        expect([true, false, null]).toContain(result.ok);
        count++;
      }
    }
  }
  console.log('Registry features', registry.size, 'operator/comparison combinations', count);
  const z = snap.zones[0];
  expect(overlap(z, { ...z, id: 'other' })).toBe(true);
  expect(distance(z.low, z)).toBe(0);
  expect(distance(z.high + 2, z)).toBeCloseTo(2);
  for (const pick of selections)
    expect(registry.get('Active Bullish FVG')!.evaluate(snap, { ...rule('Active Bullish FVG'), pick }).frame).toBe(
      '1d'
    );
});
it('describes a 35% fill 0.42% below price, with independent validity and confirmation age', () => {
  const bars = sample('1d', 3),
    price = 120 / 0.9958;
  for (const [i, c] of bars.candles.entries())
    if (i >= 3) Object.assign(c, { open: 122, high: 124, low: i === 3 ? 113 : 120.1, close: price });
  const s = compute(item, '1d', q, bars, instant);
  const r = rule('Active Bullish FVG', '1d', 'Distance', 1);
  const result = registry.get(r.feature)!.evaluate(s, r);
  expect(result).toMatchObject({ age: 3, ok: true, zone: { penetration: 35, tests: 1 } });
  expect(result.distance).toBeCloseTo(0.42, 9);
  expect(result.text).toContain('35% filled · Active · 0.42% below price');
  expect(registry.get(r.feature)!.evaluate(s, { ...r, unit: 'ATR' }).ok).toBeNull();
});
it('counts trading bars, not closures, and uses previous completed levels', () => {
  const raw = sample('1d', 3);
  const exchange = { ...item, market: 'global', exchange: 'NYSE' } as Instrument;
  const days = ['2024-07-01', '2024-07-02', '2024-07-03', '2024-07-05', '2024-07-08', '2024-07-09'];
  raw.candles.forEach((c, i) => {
    c.timestamp = days[i] + 'T00:00:00Z';
    c.expected_close_at = days[i] + (i === 2 ? 'T17:00:00Z' : 'T20:00:00Z');
  });
  const s = compute(exchange, '1d', q, { ...raw, market: 'global', exchange: 'NYSE', instrument: exchange }, instant);
  expect(registry.get('Bullish FVG')!.evaluate(s, rule('Bullish FVG')).age).toBe(3);
  expect(s.levels.get('PDH')?.origin).toBe(4);
  expect(s.levels.get('PWH')?.origin).toBeLessThan(4);
  expect(registry.get('PMH')!.evaluate(s, rule('PMH')).ok).toBeNull();
});
it('never publishes an hourly FVG from a partial quarter-hour aggregate', () => {
  const raw = series('15m', 12);
  const config = structuredClone(q);
  config.config.superview_smc_v1.timeframe = '1h';
  raw.candles.forEach((c, i) =>
    Object.assign(c, sample('1h', 0).candles[Math.floor(i / 4)], {
      timestamp: new Date(start + i * 900000).toISOString(),
      expected_close_at: new Date(start + (i + 1) * 900000).toISOString(),
    })
  );
  const at = start + 12 * 900000;
  expect(compute(item, '15m', config, raw, at - 1).zones.length).toBe(0);
  const s = compute(item, '15m', config, raw, at);
  expect(s.zones[0]).toMatchObject({ origin: 8, index: 11, availableAt: at / 1000 });
  expect(registry.get('Bullish FVG')!.evaluate(s, rule('Bullish FVG', '15m')).sourceFrame).toBe('1h');
});
it('matches zero numerically without changing the histogram classification', () => {
  const raw = series('1h', 60);
  for (const bar of raw.candles) Object.assign(bar, { open: 10, high: 11, low: 9, close: 10 });
  const s = compute(item, '1h', q, raw, instant);
  expect(s.signals.get('Zero momentum')?.on).toBe(true);
  expect(s.signals.get('Negative momentum')?.on).toBe(false);
  expect(s.signals.get('negativeRising')?.on).toBe(true);
  expect(s.signals.get('Momentum rising')?.on).toBe(false);
});
it('benchmarks deterministic cold and cached scans without a network', async () => {
  const req = query(
    rule('Bullish FVG'),
    rule('Support', '1d', 'Distance', 1),
    rule('Momentum'),
    rule('Swing bullish trend')
  );
  const items = Array.from({ length: 20 }, (_, i) => ({
    ...item,
    symbol: 'X' + i,
    instrument_id: item.instrument_id + i,
  }));
  const data = series('1d', 500);
  for (const phase of ['cold', 'cached']) {
    const before = performance.now();
    for (const instrument of items) {
      const row = await scanItem(
        { token: 0, items, query: req, refresh: false },
        instrument,
        async () => ({ ...data, instrument }),
        instant
      );
      expect(row.errors).toBe(0);
    }
    console.log(phase, '20 listings × 500 daily candles × 4 filters', Math.round(performance.now() - before), 'ms');
  }
}, 30000);
it('keeps the current bar provisional and rejects an unavailable required timeframe', async () => {
  const raw = sample('1d', 3);
  raw.forming_candle = raw.candles.pop()!;
  const at = Date.parse(raw.forming_candle.timestamp) + 100;
  expect(history(raw, item, '1d', at, true).at(-1)?.status).toBe('forming');
  expect(history(raw, item, '1d', at).at(-1)?.status).toBe('final');
  const missing = rule('Momentum', '8h');
  missing.required = true;
  const row = await scanItem(
    { query: query(group('NOT', missing)), items: [item], token: 0, refresh: false },
    item,
    async () => raw,
    at
  );
  expect(row).toMatchObject({ pass: false, unavailable: 1 });
});
