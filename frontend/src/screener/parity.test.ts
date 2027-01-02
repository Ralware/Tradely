import { describe, expect, it } from 'vitest';
import type { ReconciledCandle as Bar } from '../components/charts/candleReconcile';
import type { CandlesResponse, Instrument } from '../types/api';
import { prepareStudies } from '../indicators/prepareStudies';
import { createSnapshotEngine, settings, visibleSettings, type Snapshot } from './snapshot';
import { query, rule } from './query';
import { compute, history } from './scan';
import { registry } from './registry';

const listing = { instrument_id: 'crypto:BINANCE:BTCUSDT', market: 'crypto', exchange: 'BINANCE' } as Instrument;
function bar(time: number, open: number, high: number, low: number, close: number, seconds = 14400): Bar {
  return { time, timestamp: new Date(time * 1000).toISOString(), open, high, low, close, volume: 1,
    expected_close_at: new Date((time + seconds) * 1000).toISOString(), status: 'final' };
}
function series(n: number, seconds = 14400) {
  let seed = 42;
  const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  return Array.from({ length: n }, (_, i) => {
    const p = 100 + Math.sin(i / 9) * 6 + Math.sin(i / 69) * 13 + random() * 2;
    return bar(1704067200 + i * seconds, p, p + 0.6, p - 0.6, p + random() - 0.5, seconds);
  });
}
function read(s: Snapshot, key: string, op?: string, a?: number) {
  return registry.get(key)!.evaluate(s, rule(key, s.frame, op, a));
}
function studies(config: ReturnType<typeof settings>, frame = '4h') {
  const { superview_smc_v1: smc, superview_squeeze_v1: squeeze } = visibleSettings(config);
  return prepareStudies([], listing.instrument_id, frame, listing.market, listing.exchange, smc, squeeze);
}

describe('SuperView native output parity', () => {
  it('reuses identical inputs, isolates settings and rejects future provisional observations', () => {
    const bars = series(90);
    const last = bars.at(-1)!;
    const at = last.time * 1000 + 1000;
    const raw: CandlesResponse = {
      instrument: listing, market: listing.market, exchange: listing.exchange, interval: '4h',
      symbol: 'BTCUSDT', source: 'fixture', is_adjusted: false, freshness: 'live', is_stale: false,
      history_truncated: false, history_pages: 1, warnings: [], count: bars.length - 1,
      last_candle_at: bars.at(-2)!.timestamp,
      candles: bars.slice(0, -1), forming_candle: { ...last, observed_at: new Date(at + 1).toISOString() },
    };
    const q = query(rule('Momentum', '4h'));
    const closed = compute(listing, '4h', q, raw, at);
    expect(closed.index).toBe(88);
    expect(compute(listing, '4h', structuredClone(q), raw, at)).toBe(closed);
    expect(() => history(raw, listing, '4h', at, true)).toThrow('Unverified provisional');
    const live = compute(listing, '4h', { ...q, developing: true }, raw, at + 1);
    expect(live.index).toBe(89);
    expect(read(live, 'Momentum').reading?.confirmationTime).toBeNull();
    q.config.superview_squeeze_v1.kcLength = 6;
    const changed = compute(listing, '4h', q, raw, at);
    expect(changed.fingerprint).not.toBe(closed.fingerprint);
    expect(changed.momentum).toEqual(studies(q.config).calcSqueeze!(changed.bars));
    expect(changed.momentum).not.toEqual(closed.momentum);
  });

  it('excludes the retired Binance 4H gap at age 11 while keeping its formation and invalidation searchable', () => {
    // Reduced reproduction with flat warm-up and filler around the two observed zones.
    const bars = Array.from({ length: 80 }, (_, i) => {
      const age = 79 - i, t = 1798848000 - age * 14400;
      if (age > 61) return bar(t, 45562.22, 45666, 44952.53, 45443.09);
      if (age === 61) return bar(t, 45443.1, 49588, 45424.73, 48033.77);
      if (age === 60) return bar(t, 48033.77, 48146.68, 46698.36, 47043.86);
      if (age === 13) return bar(t, 48417.16, 50150, 48226.85, 49999.98);
      if (age === 12) return bar(t, 49999.99, 51691.63, 49952.13, 51128.1);
      if (age === 11) return bar(t, 51128.11, 51475.19, 50862.22, 51264.68);
      if (age === 10) return bar(t, 51264.68, 51305.24, 50680.44, 51068.96);
      if (age === 9) return bar(t, 51068.97, 51234.56, 49645.02, 49647.44);
      return bar(t, 48000, 49000, 47000, 48000);
    });
    const config = settings();
    const run = createSnapshotEngine(listing, '4h', config);
    const before = run(bars.slice(0, -10));
    expect(read(before, 'Bullish FVG', 'Within', 50)).toMatchObject({ ok: true, age: 1 });
    const s = run(bars);
    const chart = studies(config).calcSmc!(bars);
    expect(chart.activeZones.filter(z => z.type === 'Bullish FVG').map(z => z.bounds)).toEqual([[45666, 46698.36]]);
    expect(read(s, 'Bullish FVG', 'Within', 50)).toMatchObject({ ok: false, age: 60, count: 1 });
    expect(read(s, 'Bullish FVG formation', 'Within', 50)).toMatchObject({
      ok: true, age: 11, invalidatedAt: 1798718400,
      zone: { low: 50150, high: 50862.22, formationTime: 1798689600, confirmationTime: 1798704000 },
    });
    expect(read(s, 'Bullish FVG Invalidation', 'Exactly', 9)).toMatchObject({ ok: true, zone: { low: 50150 } });
    const cleared = run([...bars, bar(1798862400, 48000, 49000, 45000, 46000)]);
    expect(read(cleared, 'Bullish FVG', 'Within', 50).ok).toBe(false);
    expect(read(cleared, 'Bullish FVG', 'Absent').ok).toBe(true);
    expect(read(cleared, 'Bullish FVG formation', 'Exactly', 12).ok).toBe(true);
  });

  it('checks bullish and bearish structure, lifecycle, levels and momentum against the chart', () => {
    const config = settings();
    Object.assign(config.superview_smc_v1, { auto: false, threshold: 0.5, swingLength: 10 });
    config.superview_squeeze_v1.bbLength = 15;
    const bars = series(1800);
    const chart = studies(config);
    const view = chart.calcSmc!(bars);
    const s = createSnapshotEngine(listing, '4h', config)(bars);
    expect(s.frames).toEqual(view.frames);
    const events = view.frames.flatMap(f => f.observations);
    const types = new Set(events.map(e => e.type));
    const id = (o: { id: string }) => listing.instrument_id + '/4h/' + o.id;
    const active = new Set(view.activeZones.map(id));
    expect(new Set(s.activeZones.map(z => z.id))).toEqual(active);
    expect(new Set(s.zones.filter(z => z.invalid == null).map(z => z.id))).toEqual(active);
    for (const type of types) {
      const native = events.filter(e => e.type === type);
      expect(s.events.get(type)?.map(e => [e.id, e.index, e.originTime, e.confirmationTime, e.low, e.high]), type)
        .toEqual(native.map(e => [id(e), e.index, e.originTime, e.confirmationTime,
          e.bounds?.[0] ?? e.price, e.bounds?.[1] ?? e.price]));
      for (const e of native.filter(e => e.invalidates)) {
        expect(s.zones.find(z => z.id === id({ id: e.invalidates! }))?.invalid).toBe(e.index);
      }
    }
    for (const side of ['Bullish', 'Bearish']) {
      for (const scope of ['Swing', 'Internal']) {
        for (const tag of ['BOS', 'CHoCH']) {
          const key = [scope, side, tag].join(' ');
          const first = events.find(e => e.type === key)!;
          expect(read(s, key, 'Exactly', s.index - first.index)).toMatchObject({ ok: true, zone: { id: id(first) } });
        }
      }
      for (const key of [side + ' FVG', 'internal ' + side + ' OB', 'swing ' + side + ' OB']) {
        const current = view.activeZones.filter(o => o.type === key);
        expect(read(s, key, 'Exists')).toMatchObject({ ok: !!current.length, count: current.length });
        expect(read(s, key + ' count').value).toBe(current.length);
        expect(read(s, 'Active ' + key).ok).toBe(!!current.length);
        expect(read(s, key + ' formation', 'Exists').count).toBe(events.filter(e => e.type === key).length);
        const retired = read(s, 'Invalidated ' + key);
        expect(retired.ok).toBe(true);
        expect(active.has(retired.zone!.id)).toBe(false);
        expect(read(s, key + (key.endsWith('OB') ? ' Breakout' : ' Invalidation'), 'Exists').ok).toBe(true);
      }
    }
    for (const key of ['HH', 'HL', 'LH', 'LL', 'EQH', 'EQL', 'Internal High', 'Internal Low', 'Swing High', 'Swing Low']) {
      const last = events.filter(e => e.type === key).at(-1)!;
      expect(read(s, key, 'Exists')).toMatchObject({ ok: true, age: s.index - last.index, originAge: s.index - last.origin });
    }
    const levels = view.frames.flatMap(f => [f.high, f.low, ...f.ranges, ...f.previous]);
    for (const name of ['Strong High', 'Weak High', 'Strong Low', 'Weak Low', 'PDH', 'PDL', 'PWH', 'PWL',
      'PMH', 'PML', 'Premium', 'Equilibrium', 'Discount']) {
      expect(levels.some(z => z?.type === name), name).toBe(true);
    }
    const final = view.frames.at(-1)!;
    for (const z of [final.high!, final.low!, ...final.previous, ...final.ranges]) {
      expect(read(s, z.bounds ? z.type + ' boundary' : z.type).zone).toMatchObject({
        id: id(z), low: z.bounds?.[0] ?? z.price, high: z.bounds?.[1] ?? z.price, index: z.index,
      });
    }
    for (const [scope, bias] of [['Swing', final.swing], ['Internal', final.internal]] as const)
      for (const [i, word] of ['bearish', 'neutral', 'bullish'].entries())
        expect(read(s, scope + ' ' + word + ' trend').ok).toBe(bias === i - 1);
    const points = chart.calcSqueeze!(bars);
    expect(s.momentum).toEqual(points);
    const run = createSnapshotEngine(listing, '4h', config);
    for (const key of ['positiveRising', 'positiveFalling', 'negativeRising', 'negativeFalling', 'squeezeOn',
      'squeezeOff', 'noSqueeze']) {
      const index = points.findIndex(p => p.momentumState === key || p.squeeze === key);
      expect(index, key).toBeGreaterThan(0);
      expect(read(run(bars.slice(0, index + 1)), key).ok).toBe(true);
    }
  });

  it('preserves active membership past the drawing cap and while hidden', () => {
    const bars = Array.from({ length: 260 }, (_, i) =>
      bar(1704067200 + i * 14400, 101 + i * 5, 103 + i * 5, 100 + i * 5, 102 + i * 5));
    const config = settings();
    config.superview_smc_v1.auto = false;
    const shown = studies(config).calcSmc!(bars);
    const { superview_smc_v1: c, superview_squeeze_v1: m } = visibleSettings(config);
    const hidden = prepareStudies([], 'hidden', '4h', 'crypto', 'BINANCE', { ...c, gaps: false }, m).calcSmc!(bars);
    const s = createSnapshotEngine(listing, '4h', config)(bars);
    expect(shown.drawings.filter(d => d.type === 'box')).toHaveLength(460);
    expect(hidden.drawings.filter(d => d.type === 'box')).toHaveLength(0);
    expect(hidden.activeZones).toEqual(shown.activeZones);
    expect(read(s, 'Bullish FVG count').value).toBe(258);
    expect(read(s, 'Bullish FVG', 'Exactly', 257).ok).toBe(true);
    expect(read(s, 'Invalidated Bullish FVG').ok).toBe(false);
  });

  it.each(['Chart timeframe', '1h'])('waits for %s gaps and rolls back provisional touches', (target) => {
    const config = settings();
    Object.assign(config.superview_smc_v1, { timeframe: target, auto: false });
    const chart = studies(config, '15m');
    const run = createSnapshotEngine(listing, '15m', config);
    const n = target === '1h' ? 4 : 1;
    const bars = Array.from({ length: 3 * n }, (_, i) => {
      const p = [100, 110, 120][Math.floor(i / n)];
      return bar(1704067200 + 900 * i, p, p + 2, p - 2, p + 1, 900);
    });
    function check(rows: Bar[], count: number) {
      const view = chart.calcSmc!(rows), snap = run(rows);
      expect(snap.frames).toEqual(view.frames);
      expect(view.activeZones).toHaveLength(count);
      expect(snap.activeZones).toHaveLength(count);
      expect(snap.momentum).toEqual(chart.calcSqueeze!(rows));
      return snap;
    }
    check([...bars.slice(0, -1), { ...bars.at(-1)!, status: 'forming' }], 0);
    const closed = check(bars, 1);
    expect(read(closed, 'Bullish FVG')).toMatchObject({ ok: true, age: 0, originAge: n - 1 });
    const next = bar(bars.at(-1)!.time + 900, 120, 123, 97, 116, 900);
    const pending = check([...bars, { ...next, status: 'forming' }], 0);
    expect(read(pending, 'Bullish FVG Invalidation')).toMatchObject({ age: 0, zone: { confirmationTime: null } });
    check([...bars, { ...next, status: 'forming', low: 115 }], 1);
    expect(check(bars, 1).events.has('Bullish FVG Invalidation')).toBe(false);
    expect(read(check([...bars, next], 0), 'Bullish FVG Invalidation').zone?.confirmationTime)
      .toBe(next.time + 900);
    expect(closed.activeZones[0].invalid).toBeUndefined();
  });

  it.each([['15m', 900], ['1h', 3600], ['4h', 14400], ['1d', 86400]] as const)(
    'inherits the saved inputs on %s without using visual switches or overriding wait-for-close',
    (frame, seconds) => {
      const saved = visibleSettings(settings());
      Object.assign(saved.superview_smc_v1, {
        swingLength: 15, confluence: true, auto: false, timeframe: '1d', mitigation: 'Close',
        obFilter: 'Cumulative Mean Range', equalBars: 4, threshold: 0.3, stFrame: '1d', stPeriod: 3,
        stWait: false, stSource: 'Close', stWilder: false, stMultiplier: 1.5, swingOB: false,
        internal: false, internalOB: false, gaps: false, zones: false, equal: false, daily: false,
      });
      Object.assign(saved.superview_squeeze_v1, { compatibility: 'Original script', trueRange: false,
        bbLength: 11, kcLength: 7, bbMultiplier: 2.5, kcMultiplier: 1.2 });
      const config = settings(saved);
      expect(settings(visibleSettings(config))).toEqual(config);
      const chart = prepareStudies([], 'saved', frame, 'crypto', 'BINANCE', saved.superview_smc_v1, saved.superview_squeeze_v1);
      const run = createSnapshotEngine(listing, frame, config);
      const bars = series(517, seconds);
      for (const rows of [bars.slice(0, -1), [...bars.slice(0, -1), { ...bars.at(-1)!, status: 'forming' as const }], bars]) {
        const s = run(rows), view = chart.calcSmc!(rows);
        expect(s.frames).toEqual(view.frames);
        expect(s.momentum).toEqual(chart.calcSqueeze!(rows));
        const band = chart.calcTrend!(rows).at(-1)!;
        expect(s.values.get('SuperTrend band')).toBe(band.trend === 1 ? band.up : band.down);
        expect(s.signals.get('SuperTrend bullish')!.on).toBe(band.trend === 1);
      }
    }
  );
});
