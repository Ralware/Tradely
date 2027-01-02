// SMC observations © LuxAlgo, adapted under CC BY-NC-SA 4.0. Momentum by LazyBear.
import type { ReconciledCandle as Bar } from '../components/charts/candleReconcile';
import type { Instrument } from '../types/api';
import { researchIndicators } from '../indicators/researchRegistry';
import { parseSettings, researchDefaults, researchFields } from '../indicators/researchSettings';
import { supportsGapTimeframe, type StructureFrame } from '../indicators/smc';
import type { Settings } from '../indicators/preferences';
import type { SqueezePoint } from '../indicators/squeezeMomentum';
import { periodKey } from '../indicators/periods';
import { sameOhlc } from '../indicators/ohlc';

export const inputs = {
  superview_smc_v1: [
    'swingLength',
    'confluence',
    'obFilter',
    'mitigation',
    'equalBars',
    'threshold',
    'auto',
    'timeframe',
    'stPeriod',
    'stSource',
    'stMultiplier',
    'stWilder',
    'stFrame',
    'stWait',
  ],
  superview_squeeze_v1: ['bbLength', 'bbMultiplier', 'kcLength', 'kcMultiplier', 'trueRange', 'compatibility'],
};
export type Config = Record<keyof typeof inputs, Settings>;
export function settings(source?: Config): Config {
  function pick(k: keyof Config) {
    const defaults = researchDefaults(k);
    const values = source ? parseSettings(k, { ...defaults, ...source[k] }) : defaults;
    return Object.fromEntries(
      researchFields[k].filter((f) => inputs[k].includes(f.key)).map((f) => [f.key, values[f.key]])
    );
  }
  return { superview_smc_v1: pick('superview_smc_v1'), superview_squeeze_v1: pick('superview_squeeze_v1') };
}
export function visibleSettings(config: Config): Config {
  return {
    superview_smc_v1: {
      ...researchDefaults('superview_smc_v1'),
      ...config.superview_smc_v1,
      enabled: true,
      points: true,
      gaps: true,
      internal: true,
      swing: true,
      internalOB: true,
      swingOB: true,
      equal: true,
      extremes: true,
      daily: true,
      weekly: true,
      monthly: true,
      zones: true,
      stEnabled: true,
    },
    superview_squeeze_v1: {
      ...researchDefaults('superview_squeeze_v1'),
      ...config.superview_squeeze_v1,
      enabled: true,
    },
  };
}
export interface Level {
  id: string;
  type: string;
  origin: number;
  index: number;
  direction: number;
  low: number;
  high: number;
  originTime: number;
  formationTime: number;
  availableAt: number | null;
  confirmationTime: number | null;
  first?: number;
  latest?: number;
  tests: number;
  penetration: number;
  lastContact?: number;
  invalid?: number;
  interactions: number[];
}
export type Signal = { on: boolean; since: number; known: number };
export type EventMap = Map<string, Level[]>;
export interface Snapshot {
  bars: readonly Bar[];
  frame: string;
  gapFrame: string;
  gapReady: boolean;
  gapPeriods: number;
  config: Config;
  instrument: Instrument;
  events: EventMap;
  levels: Map<string, Level>;
  zones: Level[];
  signals: Map<string, Signal>;
  values: Map<string, number>;
  momentum: readonly SqueezePoint[];
  atr: number;
  price: number;
  index: number;
  support: Level[];
  resistance: Level[];
  fingerprint: string;
  native: StructureFrame;
}
export function distance(p: number, z: Pick<Level, 'low' | 'high'>) {
  return Math.max(z.low - p, p - z.high, 0);
}
export function overlap(a: Level, b: Level) {
  return a.id !== b.id && a.low <= b.high && b.low <= a.high;
}
export function contact(z: Level, bar: Bar, i: number, knownAtOpen = false) {
  if ((!knownAtOpen && i <= z.index) || z.invalid !== undefined) return;
  const hit = bar.low <= z.high && bar.high >= z.low;
  const depth = z.direction === 1 ? z.high - bar.low : bar.high - z.low;
  if (z.high > z.low) z.penetration = Math.max(z.penetration, Math.min(100, (100 * depth) / (z.high - z.low)));
  if (!hit) return;
  if (z.lastContact !== i - 1) {
    z.tests++;
    z.interactions.push(i);
    z.first ??= i;
    z.latest = i;
  }
  z.lastContact = i;
}
function classify(z: Level, p: number) {
  return z.high < p ? 1 : z.low > p ? -1 : z.direction;
}
export function createSnapshotEngine(instrument: Instrument, frame: string, config: Config, developing = false) {
  const { market, exchange } = instrument;
  const { superview_smc_v1: c, superview_squeeze_v1: m } = visibleSettings(config);
  const gapFrame = c.timeframe === 'Chart timeframe' ? frame : String(c.timeframe);
  const canGap = supportsGapTimeframe(gapFrame, frame, market, exchange);
  const fingerprint = JSON.stringify(settings(config));
  const frames: StructureFrame[] = [];
  const smc = researchIndicators.superview_smc_v1.createSmc(c, frame, market, {
    exchange,
    confirmedGapsOnly: true,
    previousSameTimeframeLevels: true,
    developing,
    observe: (f) => {
      frames[f.index] = f;
    },
  });
  const squeeze = researchIndicators.superview_squeeze_v1.create({
    bbLength: Number(m.bbLength),
    bbMultiplier: Number(m.bbMultiplier),
    kcLength: Number(m.kcLength),
    kcMultiplier: Number(m.kcMultiplier),
    trueRange: Boolean(m.trueRange),
    compatibility: String(m.compatibility),
  });
  const trend = researchIndicators.superview_smc_v1.createTrend(
    {
      atrPeriod: Number(c.stPeriod),
      source: String(c.stSource),
      multiplier: Number(c.stMultiplier),
      wilder: Boolean(c.stWilder),
      timeframe: String(c.stFrame),
      waitForClose: !developing || Boolean(c.stWait),
    },
    frame,
    market,
    exchange
  );
  let last: Snapshot | undefined;
  let priorDelay = 0;
  return (bars: readonly Bar[], delay = 0): Snapshot => {
    if (!bars.length) throw Error('Insufficient data');
    if (
      last &&
      delay === priorDelay &&
      last.bars.length === bars.length &&
      bars.every((b, i) => sameOhlc(b, last!.bars[i]) && b.volume === last!.bars[i].volume)
    )
      return last;
    priorDelay = delay;
    smc(bars);
    frames.length = bars.length;
    const momentum = squeeze(bars);
    const bands = trend(bars);
    const events: EventMap = new Map(),
      levels = new Map<string, Level>(),
      signals = new Map<string, Signal>(),
      values = new Map<string, number>();
    const zones: Level[] = [],
      active = new Map<string, Level>();
    const pivots = new Map<string, Level>();
    let bandIndex = -1,
      gapPeriods = 0,
      lastBucket = NaN,
      work = 0;
    const level = (type: string, index: number, origin: number, direction: number, low: number, high = low): Level => {
      const bar = bars[index];
      const at = bar.status === 'final' ? Date.parse(bar.expected_close_at!) / 1000 : null;
      return {
        type,
        index,
        origin,
        direction,
        low,
        high,
        tests: 0,
        penetration: 0,
        interactions: [],
        id: [instrument.instrument_id, frame, type, bars[origin].time, bar.time].join('/'),
        originTime: bars[origin].time,
        formationTime: bar.time,
        availableAt: at === null ? null : at + delay,
        confirmationTime: at,
      };
    };
    const push = (key: string, z: Level) => {
      const list = events.get(key) ?? [];
      list.push(z);
      events.set(key, list);
    };
    for (let i = 0; i < bars.length; i++) {
      const f = frames[i],
        bar = bars[i],
        prev = bars[i - 1],
        p = bar.close;
      if (canGap) {
        const bucket = gapFrame === frame ? bar.time : periodKey(bar.time, gapFrame, frame, market, exchange);
        if (lastBucket !== bucket) {
          gapPeriods++;
          lastBucket = bucket;
        }
      }
      work += active.size + levels.size;
      if (work > 3000000) throw Error('History exceeds zone processing budget');
      const signal = (name: string, on: boolean) => {
        const old = signals.get(name);
        if (!old || old.on !== on) signals.set(name, { on, since: i, known: old?.known ?? i });
      };
      const event = (type: string, direction = 0, z?: Level) => {
        const result = level(type, i, z?.origin ?? i, direction, z?.low ?? p, z?.high);
        if (z) result.id += '/' + z.id;
        push(type, result);
      };
      function interact(z: Level, key: string, dir: number) {
        const high = dir === -1;
        const through = high ? p > z.high : p < z.low;
        const hit = bar.low <= z.high && bar.high >= z.low;
        const back = high ? p < z.low : p > z.high;
        if (through && (high ? prev.close <= z.high : prev.close >= z.low)) event(key + ' breakout', -dir, z);
        if (hit) {
          event(key + ' touch', dir, z);
          if (back) event(key + ' rejection', dir, z);
          if (back && (high ? bar.high > z.high : bar.low < z.low)) event(key + ' sweep', dir, z);
          if (z.lastContact !== i - 1 && (high ? prev.close < z.low : prev.close > z.high))
            event(key + ' retest', dir, z);
        }
      }
      for (const [name, origin] of Object.entries(f.previous)) {
        if (levels.get(name)?.origin === origin) continue;
        const high = name.endsWith('H');
        levels.set(name, level(name, i, origin, high ? -1 : 1, high ? bars[origin].high : bars[origin].low));
      }
      if (prev) {
        for (const z of levels.values()) {
          interact(z, z.type, z.direction);
          const side = classify(z, prev.close);
          interact(z, side === 1 ? 'Support' : 'Resistance', side);
          contact(z, bar, i, /^P[DMW][HL]$/.test(z.type));
        }
        for (const z of active.values()) {
          interact(z, z.direction === 1 ? 'Support' : 'Resistance', z.direction);
          contact(z, bar, i);
        }
      }
      for (const o of f.observations) {
        const key = o.type + '/' + o.created;
        if (o.invalidated) {
          const z = active.get(key);
          if (z) {
            z.invalid = i;
            active.delete(key);
            event(o.type + (o.type.endsWith('OB') ? ' Breakout' : ' Invalidation'), -o.direction, z);
          }
          continue;
        }
        const z = level(o.type, i, o.origin, o.direction, o.bounds?.[0] ?? o.price, o.bounds?.[1]);
        push(z.type, z);
        if (o.bounds) {
          zones.push(z);
          active.set(key, z);
        } else if (/^(Internal|Swing) (High|Low)$|^EQ[HL]$/.test(z.type)) {
          levels.set(z.type, z);
          if (z.type.startsWith('Swing')) {
            const before = pivots.get(z.type);
            const a = before && momentum[before.origin].momentum,
              b = momentum[z.origin].momentum;
            if (before && a != null && b != null && z.direction * (z.low - before.low) < 0 && z.direction * (b - a) > 0)
              event(z.direction === 1 ? 'Bullish divergence' : 'Bearish divergence', z.direction, z);
            pivots.set(z.type, z);
          }
        }
      }
      for (const [side, point, dir] of [
        ['High', f.high, -1],
        ['Low', f.low, 1],
      ] as const) {
        if (!point) continue;
        const strong = f.displayBias === dir;
        const name = (strong ? 'Strong ' : 'Weak ') + side;
        levels.delete((strong ? 'Weak ' : 'Strong ') + side);
        if (levels.get(name)?.origin !== point.index) levels.set(name, level(name, i, point.index, dir, point.level));
      }
      if (!f.high || !f.low || f.high.level <= f.low.level) {
        for (const key of [
          'Premium',
          'Discount',
          'Equilibrium',
          'Upper half',
          'Lower half',
          'Above equilibrium',
          'Below equilibrium',
        ]) {
          levels.delete(key);
          signals.delete(key);
        }
        values.delete('Swing percentile');
      } else {
        const lo = f.low.level,
          range = f.high.level - lo;
        const rank = (100 * (p - lo)) / range;
        values.set('Swing percentile', rank);
        signal('Upper half', rank > 50);
        signal('Lower half', rank < 50);
        signal('Above equilibrium', rank > 52.5);
        signal('Below equilibrium', rank < 47.5);
        for (const [name, bottom, top, dir] of [
          ['Premium', 0.95, 1, -1],
          ['Discount', 0, 0.05, 1],
          ['Equilibrium', 0.475, 0.525, p < lo + range / 2 ? -1 : 1],
        ] as const) {
          const l = lo + bottom * range,
            h = lo + top * range;
          if (levels.get(name)?.low !== l || levels.get(name)?.high !== h)
            levels.set(name, level(name, i, i, dir, l, h));
          const on = p >= l && p <= h,
            old = signals.get(name);
          if (old && on !== old.on) event(name + (on ? ' entry' : ' exit'), dir, levels.get(name));
          signal(name, on);
        }
      }
      for (const [scope, bias] of [
        ['Internal', f.internal],
        ['Swing', f.swing],
      ] as const) {
        for (const [word, dir] of [
          ['bullish', 1],
          ['bearish', -1],
          ['neutral', 0],
        ] as const)
          signal(scope + ' ' + word + ' trend', bias === dir);
        values.set(
          scope + ' trend duration',
          i -
            signals.get(scope + (bias === 1 ? ' bullish' : bias === -1 ? ' bearish' : ' neutral') + ' trend')!.since +
            1
        );
      }
      signal('Structure alignment', f.swing * f.internal === 1);
      signal('Structure disagreement', f.swing * f.internal === -1);
      while (bands[bandIndex + 1]?.time <= bar.time) {
        const band = bands[++bandIndex];
        if (band.atr !== null && (!band.provisional || developing)) {
          signal('SuperTrend bullish', band.trend === 1);
          signal('SuperTrend bearish', band.trend === -1);
          if (band.changed) event(band.trend === 1 ? 'SuperTrend buy' : 'SuperTrend sell', band.trend);
          values.set('SuperTrend band', Number(band.trend === 1 ? band.up : band.down));
        }
      }
      const point = momentum[i],
        v = point.momentum,
        a = momentum[i - 1]?.momentum,
        b = momentum[i - 2]?.momentum;
      if (v != null) {
        values.set('Momentum', v);
        for (const state of ['positiveRising', 'positiveFalling', 'negativeRising', 'negativeFalling'])
          signal(state, point.momentumState === state);
        signal('Positive momentum', v > 0);
        signal('Negative momentum', v < 0);
        signal('Zero momentum', v === 0);
        signal('Momentum alignment', v * f.swing > 0);
        signal('Momentum disagreement', v * f.swing < 0);
        values.set('Momentum duration', i - signals.get(point.momentumState!)!.since + 1);
        if (a != null) {
          values.set('Previous momentum', a);
          values.set('Momentum slope', v - a);
          signal('Momentum rising', v > a);
          signal('Momentum falling', v < a);
          if (v > 0 && a <= 0) event('Bullish zero crossover', 1);
          if (v < 0 && a >= 0) event('Bearish zero crossover', -1);
          if (v > 0 && a < 0) event('Negative to positive', 1);
          if (v < 0 && a > 0) event('Positive to negative', -1);
          if (b != null) {
            values.set('Momentum acceleration', v - 2 * a + b);
            if ((v - a) * (a - b) < 0) event('Momentum reversal', Math.sign(v - a));
            if (v > a && a < b && a > 0) event('Positive falling to rising', 1);
            if (v > a && v < 0 && a < b) event('Negative falling to rising', 1);
          }
        }
      }
      if (point.squeeze) {
        for (const s of ['squeezeOn', 'squeezeOff', 'noSqueeze']) signal(s, s === point.squeeze);
        values.set('Squeeze duration', i - signals.get(point.squeeze)!.since + 1);
        const lastState = momentum[i - 1]?.squeeze;
        if (lastState && lastState !== point.squeeze) {
          if (point.squeeze === 'squeezeOn') event('Squeeze activation');
          if (lastState === 'squeezeOn') {
            event('Squeeze release');
            if (v != null && v !== 0) event(v > 0 ? 'Bullish release' : 'Bearish release', Math.sign(v));
            if (a != null && v != null && a !== v)
              event(v > a ? 'Rising release' : 'Falling release', Math.sign(v - a));
          }
        }
      }
    }
    const index = bars.length - 1,
      price = bars[index].close,
      native = frames[index],
      atr = native.atr;
    const candidates = [...levels.values(), ...active.values()].filter(
      (z) => !/^EQ/.test(z.type) || !events.get(z.type + ' breakout')?.some((e) => e.index > z.index)
    );
    function side(dir: number) {
      return candidates
        .filter(
          (z) =>
            (z.type.endsWith('OB') || z.type.endsWith('FVG') ? z.direction : classify(z, price)) === dir &&
            (dir === 1 ? z.low <= price : z.high >= price)
        )
        .sort((a, b) => distance(price, a) - distance(price, b));
    }
    const gapReady = canGap;
    last = {
      bars,
      index,
      price,
      atr,
      native,
      events,
      levels,
      values,
      zones,
      signals,
      support: side(1),
      resistance: side(-1),
      momentum,
      config,
      frame,
      gapFrame,
      gapReady,
      gapPeriods,
      fingerprint,
      instrument,
    };
    return last;
  };
}
