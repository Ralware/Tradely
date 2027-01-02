// SMC observations © LuxAlgo, adapted under CC BY-NC-SA 4.0. Momentum by LazyBear.
import type { ReconciledCandle as Bar } from '../components/charts/candleReconcile';
import type { Instrument } from '../types/api';
import { createStudies } from '../indicators/prepareStudies';
import { parseSettings, researchDefaults, researchFields } from '../indicators/researchSettings';
import type { StructureFrame, Observation } from '../indicators/smc';
import type { Settings } from '../indicators/preferences';
import type { SqueezePoint } from '../indicators/squeezeMomentum';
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
  invalidationConfirmedAt?: number | null;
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
  gapReadyIndex?: number;
  config: Config;
  instrument: Instrument;
  events: EventMap;
  levels: Map<string, Level>;
  zones: Level[];
  activeZones: Level[];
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
  frames: readonly StructureFrame[];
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
export function createSnapshotEngine(instrument: Instrument, frame: string, config: Config) {
  const { market, exchange } = instrument;
  config = settings(config);
  const { superview_smc_v1: c, superview_squeeze_v1: m } = visibleSettings(config);
  const fingerprint = JSON.stringify(config);
  const studies = createStudies(frame, market, exchange, c, m, true);
  let last: Snapshot | undefined;
  let priorDelay = 0;
  let priorInteractions: string | undefined;
  return (bars: readonly Bar[], delay = 0, interactions?: string[]): Snapshot => {
    const requested = interactions && new Set(interactions);
    const interactionKey = interactions?.join('|');
    if (!bars.length) throw Error('Insufficient data');
    if (
      last &&
      delay === priorDelay && interactionKey === priorInteractions &&
      last.bars.length === bars.length &&
      bars.every((b, i) => sameOhlc(b, last!.bars[i]) && b.volume === last!.bars[i].volume)
    )
      return last;
    const { frames, activeZones, gapFrame, gapPeriods, gapReadyIndex, gapSupported } = studies.calcSmc!(bars);
    const momentum = studies.calcSqueeze!(bars);
    const bands = studies.calcTrend!(bars);
    const events: EventMap = new Map(),
      levels = new Map<string, Level>(),
      signals = new Map<string, Signal>(),
      values = new Map<string, number>();
    const zones = new Map<string, Level>();
    // Interaction metrics only. The engine owns formation, retirement and current membership.
    const tracking = new Map<string, Level>();
    const pivots = new Map<string, Level>();
    let bandIndex = -1, work = 0;
    function nativeLevel(o: Observation): Level {
      return {
        type: o.type, index: o.index, origin: o.origin, direction: o.direction,
        low: o.bounds?.[0] ?? o.price, high: o.bounds?.[1] ?? o.price,
        tests: 0, penetration: 0, interactions: [],
        id: [instrument.instrument_id, frame, o.id].join('/'),
        originTime: o.originTime, formationTime: o.time, confirmationTime: o.confirmationTime,
        availableAt: o.confirmationTime == null ? null : o.confirmationTime + delay,
      };
    }
    const push = (key: string, z: Level) => {
      const list = events.get(key) ?? [];
      list.push(z);
      events.set(key, list);
    };
    // Keep full native history. Unrequested derived touch/sweep histories can
    // otherwise dwarf the candles. Retain only the 18 most recent for Details.
    const recent: Array<() => void> = [];
    let cursor = 0;
    for (let i = 0; i < bars.length; i++) {
      const f = frames[i],
        bar = bars[i],
        prev = bars[i - 1],
        p = bar.close;
      work += tracking.size + levels.size;
      if (work > 3000000) throw Error('History exceeds zone processing budget');
      const signal = (name: string, on: boolean) => {
        const old = signals.get(name);
        if (!old || old.on !== on) signals.set(name, { on, since: i, known: old?.known ?? i });
      };
      const event = (type: string, direction = 0, z?: Level) => {
        const origin = z?.origin ?? i, originTime = bars[origin].time;
        const confirmationTime = bar.status === 'final' ? Date.parse(bar.expected_close_at!) / 1000 : null;
        push(type, {
          type, index: i, origin, originTime, direction, low: z?.low ?? p, high: z?.high ?? p,
          tests: 0, penetration: 0, interactions: [],
          id: [instrument.instrument_id, frame, type, originTime, bar.time, ...(z ? [z.id] : [])].join('/'),
          formationTime: bar.time, confirmationTime, availableAt: confirmationTime == null ? null : confirmationTime + delay,
        });
      };
      function interaction(key: string, dir: number, z: Level) {
        if (!requested || requested.has(key) || key === 'EQH breakout' || key === 'EQL breakout') event(key, dir, z);
        else recent[cursor++ % 18] = () => event(key, dir, z);
      }
      function interact(z: Level, key: string, dir: number) {
        const high = dir === -1;
        const through = high ? p > z.high : p < z.low;
        if (through && (high ? prev.close <= z.high : prev.close >= z.low)) interaction(key + ' breakout', -dir, z);
        if (bar.low > z.high || bar.high < z.low) return;
        const back = high ? p < z.low : p > z.high;
        interaction(key + ' touch', dir, z);
        if (back) interaction(key + ' rejection', dir, z);
        if (back && (high ? bar.high > z.high : bar.low < z.low)) interaction(key + ' sweep', dir, z);
        if (z.lastContact !== i - 1 && (high ? prev.close < z.low : prev.close > z.high))
          interaction(key + ' retest', dir, z);
      }
      for (const point of f.previous) {
        if (point.index === i) levels.set(point.type, nativeLevel(point));
      }
      if (prev) {
        for (const z of levels.values()) {
          interact(z, z.type, z.direction);
          const side = classify(z, prev.close);
          interact(z, side === 1 ? 'Support' : 'Resistance', side);
          contact(z, bar, i, /^P[DMW][HL]$/.test(z.type));
        }
        for (const z of tracking.values()) {
          interact(z, z.direction === 1 ? 'Support' : 'Resistance', z.direction);
          contact(z, bar, i);
        }
      }
      for (const o of f.observations) {
        const z = nativeLevel(o);
        push(z.type, z);
        if (o.invalidates) {
          const retired = zones.get(o.invalidates)!;
          retired.invalid = o.index;
          retired.invalidationConfirmedAt = o.confirmationTime;
          tracking.delete(o.invalidates);
        } else if (o.bounds) {
          zones.set(o.id, z);
          tracking.set(o.id, z);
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
      for (const point of [f.high, f.low]) {
        if (!point || point.index !== i) continue;
        const side = point.direction === -1 ? 'High' : 'Low';
        levels.delete('Strong ' + side);
        levels.delete('Weak ' + side);
        levels.set(point.type, nativeLevel(point));
      }
      if (!f.high || !f.low) {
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
        const range = f.high.price - f.low.price;
        if (range > 0) {
          const rank = (100 * (p - f.low.price)) / range;
          values.set('Swing percentile', rank);
          signal('Upper half', rank > 50);
          signal('Lower half', rank < 50);
        } else {
          values.delete('Swing percentile');
          signals.delete('Upper half');
          signals.delete('Lower half');
        }
        for (const point of f.ranges) {
          const { type: name, direction: dir } = point;
          const [l, h] = point.bounds!;
          if (point.index === i) levels.set(name, nativeLevel(point));
          if (name === 'Equilibrium') {
            signal('Above equilibrium', p > h);
            signal('Below equilibrium', p < l);
          }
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
        if (band.atr !== null) {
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
    for (let n = Math.max(0, cursor - recent.length); n < cursor; n++) recent[n % 18]();
    const index = bars.length - 1,
      price = bars[index].close,
      native = frames[index],
      atr = native.atr;
    const active = activeZones.map(o => zones.get(o.id)!).sort((a, b) => a.index - b.index);
    const candidates = [...levels.values(), ...active].filter(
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
    priorDelay = delay;
    priorInteractions = interactionKey;
    last = {
      bars,
      index,
      price,
      atr,
      native,
      events,
      levels,
      values,
      zones: [...zones.values()],
      activeZones: active,
      frames,
      signals,
      support: side(1),
      resistance: side(-1),
      momentum,
      config,
      frame,
      gapFrame,
      gapReady: gapSupported,
      gapPeriods, gapReadyIndex,
      fingerprint,
      instrument,
    };
    return last;
  };
}
