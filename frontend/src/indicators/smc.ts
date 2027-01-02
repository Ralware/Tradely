// © LuxAlgo. Pine v5 adaptation under CC BY-NC-SA 4.0.
// https://creativecommons.org/licenses/by-nc-sa/4.0/
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import { knownPeriodClose, periodKey, supportsGapTimeframe, closesIntradayBucket } from './periods';
import { sameOhlc } from './ohlc';
export { supportsGapTimeframe } from './periods';
import type { Market } from '../types/api';
import type { Settings } from './preferences';

export interface Drawing {
  type: 'line' | 'label' | 'box';
  from: number;
  to: number;
  y: number;
  endY?: number;
  color: string;
  label?: string;
  size?: string;
  style?: string;
  below?: boolean;
  extend?: boolean;
  originTime?: number;
  availableAt?: number;
}
interface Pivot { level: number; index: number; crossed: boolean }
interface Structure { leg: 0 | 1; bias: number; high?: Pivot; low?: Pivot }
interface Block { zone: Observation; high: number; low: number; direction: number }
interface Gap { from: number; zone?: Observation; to: number; top: number; bottom: number; direction: number }
interface PeriodLevels { key: number; high: number; low: number }
export interface SmcEvent { type: string; time: number; confirmed: boolean; originTime?: number; availableAt?: number }
export interface SmcResult {
  drawings: Drawing[];
  events: SmcEvent[];
  colors: Map<number, string>;
  frames: readonly StructureFrame[];
  activeZones: readonly Observation[];
  gapFrame: string;
  gapSupported: boolean;
  gapPeriods: number;
  gapReadyIndex?: number;
}

const emptyStructure = (): Structure => ({ leg: 0, bias: 0 });

function nextPivot(bars: readonly ReconciledCandle[], i: number, length: number, state: Structure) {
  const index = i - length;
  if (index < 0) return;
  const pivot = bars[index];
  let newHigh = true;
  let newLow = true;
  for (let n = index + 1; n <= i && (newHigh || newLow); n++) {
    newHigh &&= pivot.high > bars[n].high;
    newLow &&= pivot.low < bars[n].low;
  }
  const leg = newHigh ? 0 : newLow ? 1 : state.leg;
  if (state.leg === leg) return;
  state.leg = leg;
  const side = leg === 0 ? 'high' : 'low';
  const old = state[side];
  const next = { level: pivot[side], index, crossed: false };
  state[side] = next;
  return { side, old, next };
}

// Indices are relative to this replay prefix. IDs remain stable when the prefix shifts.
export interface Observation {
  id: string;
  type: string;
  origin: number;
  index: number;
  originTime: number;
  time: number;
  confirmationTime: number | null;
  price: number;
  direction: number;
  bounds?: [number, number];
  invalidates?: string;
}
export interface StructureFrame {
  index: number;
  internal: number;
  swing: number;
  high?: Observation;
  low?: Observation;
  ranges: readonly Observation[];
  atr: number;
  observations: readonly Observation[];
  previous: readonly Observation[];
}

interface SmcOptions {
  headless?: boolean;
  exchange?: string;
  confirmedGapsOnly?: boolean;
  previousSameTimeframeLevels?: boolean;
  configurableZoneOpacity?: boolean;
}

function createReplay(config: Settings, timeframe: string, market: Market | undefined, options: SmcOptions) {
  const { exchange, confirmedGapsOnly, previousSameTimeframeLevels, configurableZoneOpacity } = options;
  let bars: readonly ReconciledCandle[] = [];
  let internal = emptyStructure();
  let swing = emptyStructure();
  let equal = emptyStructure();
  let blocks = { internal: [] as Block[], swing: [] as Block[] };
  let events: SmcEvent[] = [];
  let drawings: Drawing[] = [];
  let present = new Map<string, Drawing>();
  const colors = new Map<number, string>();
  let gaps: (Gap & { zone: Observation })[] = [];
  let gapPeriods = 0;
  let gapReadyIndex: number | undefined;
  const frames: StructureFrame[] = [];
  const highs: number[] = [];
  const lows: number[] = [];
  const mono = config.style === 'Monochrome';
  const color = (scope: string, direction: number, suffix = 'Color') =>
    mono ? (direction === 1 ? '#b2b5be' : '#5d606b') : String(config[scope + (direction === 1 ? 'Bull' : 'Bear') + suffix]);
  let activeIndex = 0;
  let observations: Observation[] = [];
  function observation(type: string, origin: number, direction: number, price: number,
    bounds?: [number, number], invalidates?: string): Observation {
    const bar = bars[activeIndex];
    const originTime = bars[origin].time;
    const close = Date.parse(bar.expected_close_at ?? '') / 1000;
    return { type, origin, index: activeIndex, originTime, time: bar.time, price, direction, bounds, invalidates,
      id: [type, originTime, bar.time, ...(invalidates ? [invalidates] : [])].join('/'),
      confirmationTime: bar.status === 'final' && Number.isFinite(close) ? close : null };
  }
  function record(type: string, origin: number, direction: number, price: number,
    bounds?: [number, number], invalidates?: string) {
    const item = observation(type, origin, direction, price, bounds, invalidates);
    observations.push(item);
    return item;
  }
  function zone(type: string, origin: number, direction: number, a: number, b: number) {
    return record(type, origin, direction, (a + b) / 2, [Math.min(a, b), Math.max(a, b)]);
  }
  function invalidate(item: Observation) {
    const type = item.type + (item.type.endsWith('OB') ? ' Breakout' : ' Invalidation');
    return record(type, item.origin, -item.direction, item.price, item.bounds, item.id);
  }
  function availability(from: number, index: number) {
    const availableAt = Date.parse(bars[index]?.expected_close_at ?? '') / 1000;
    return bars[index]?.status === 'final' && Number.isFinite(availableAt)
      ? { originTime: bars[from]?.time, availableAt } : {};
  }
  const plot = (group: string, base: Drawing) => {
    if (options.headless) return;
    const drawing = { ...base, ...availability(base.from, activeIndex) };
    if (config.mode === 'Present') present.set(group, drawing);
    else {
      drawings.push(drawing);
      if (drawings.length > 1000) drawings.shift();
    }
  };
  // Legacy chart event stream is a bounded projection of the same observations.
  const emit = (item: Observation, confirmed = bars[item.index].status === 'final') => {
    events.push({ type: item.type, time: item.time, confirmed,
      ...(confirmed ? availability(item.origin, item.index) : {}) });
    if (events.length > 500) events.shift();
  };
  let atr = NaN;
  let trSum = 0;
  let rangeSum = 0;
  let trailingHigh: Pivot | undefined;
  let trailingLow: Pivot | undefined;
  let trailingStart = 0;
  let displayHigh: Pivot | undefined;
  let displayLow: Pivot | undefined;
  let displayStart = 0;
  let displayBias = 0;
  const gapFrame = config.timeframe === 'Chart timeframe' ? timeframe : String(config.timeframe);
  const gapSupported = supportsGapTimeframe(gapFrame, timeframe, market, exchange);
  const levelTypes = ([['daily', '1d', 'D'], ['weekly', '1wk', 'W'], ['monthly', '1mo', 'M']] as const)
    .filter(([, interval]) => supportsGapTimeframe(interval, timeframe, market, exchange));
  let levels: Partial<Record<string, { current: PeriodLevels; previous?: PeriodLevels; beforeLatest?: PeriodLevels }>> = {};
  let aggregate: { key: number; first: number; high: number; low: number; open: number; close: number; published?: boolean; contiguous: boolean; lastClose: number } | undefined;
  let historical: NonNullable<typeof aggregate>[] = [];
  let deltaSum = 0;
  function gapCandidate(current: NonNullable<typeof aggregate>) {
    const previous = historical.at(-1);
    const earlier = historical.at(-2);
    if (!previous || !earlier || !current.first) return { delta: 0, gap: null };
    if (confirmedGapsOnly && gapFrame !== timeframe && market === 'crypto'
      && (!earlier.published || !previous.published || !current.contiguous
        || knownPeriodClose(earlier.key, gapFrame, market) !== previous.key
        || knownPeriodClose(previous.key, gapFrame, market) !== current.key)) return { delta: 0, gap: null };
    const delta = (previous.close - previous.open) / (previous.open * 100);
    const threshold = config.auto ? 2 * (deltaSum + Math.abs(delta)) / current.first : 0;
    const bullish = current.low > earlier.high && previous.close > earlier.high && delta > threshold;
    const bearish = current.high < earlier.low && previous.close < earlier.low && -delta > threshold;
    const gap: Gap | null = bullish || bearish ? {
      from: previous.first, to: current.first + Number(config.extend),
      top: bullish ? current.low : earlier.low, bottom: bullish ? earlier.high : current.high,
      direction: bullish ? 1 : -1,
    } : null;
    return { delta: Math.abs(delta), gap, ready: true };
  }

  function gapName(gap: Gap) {
    return gap.direction === 1 ? 'Bullish FVG' : 'Bearish FVG';
  }

  function detectGap(current: NonNullable<typeof aggregate>, confirmed: boolean) {
    const { delta, gap, ready } = gapCandidate(current);
    if (ready && confirmed) gapReadyIndex ??= activeIndex;
    deltaSum += delta;
    if (!gap) return;
    const item = zone(gapName(gap), current.first, gap.direction, gap.bottom, gap.top);
    gaps.unshift({ ...gap, zone: item });
    if (config.gaps) emit(item, confirmed);
  }

  function advance(i: number) {
    activeIndex = i;
    observations = [];
    const bar = bars[i];
    const before = bars[i - 1];
    for (const [name, interval] of levelTypes) {
      const key = periodKey(bar.time, interval, timeframe, market, exchange);
      const tracker = levels[name];
      const old = tracker?.current;
      const same = old?.key === key;
      levels[name] = {
        current: same ? { key, high: bar.high > bars[old.high].high ? i : old.high,
          low: bar.low < bars[old.low].low ? i : old.low } : { key, high: i, low: i },
        previous: same ? tracker?.previous : old,
        beforeLatest: old,
      };
    }
    if (!options.headless && config.candles) colors.set(bar.time, color('swing', internal.bias === 1 ? 1 : -1));
    const tr = before ? Math.max(bar.high - bar.low, Math.abs(bar.high - before.close), Math.abs(bar.low - before.close)) : bar.high - bar.low;
    trSum += tr;
    if (before) rangeSum += tr;
    if (i === 199) atr = trSum / 200;
    else if (i > 199) atr += (tr - atr) / 200;
    const volatility = config.obFilter === 'ATR' ? atr : i ? rangeSum / i : NaN;
    const wide = bar.high - bar.low >= 2 * volatility;
    highs.push(wide ? bar.low : bar.high);
    lows.push(wide ? bar.high : bar.low);

    if (trailingHigh && bar.high >= trailingHigh.level) trailingHigh = { level: bar.high, index: i, crossed: false };
    if (trailingLow && bar.low <= trailingLow.level) trailingLow = { level: bar.low, index: i, crossed: false };
    displayHigh = trailingHigh;
    displayLow = trailingLow;
    displayStart = trailingStart;
    displayBias = swing.bias;
    const oldLevels = { internal: { high: internal.high?.level, low: internal.low?.level }, swing: { high: swing.high?.level, low: swing.low?.level } };
    const swingPivot = nextPivot(bars, i, Number(config.swingLength), swing);
    const internalPivot = nextPivot(bars, i, 5, internal);
    for (const [scope, pivot] of [['Internal', internalPivot], ['Swing', swingPivot]] as const) {
      if (pivot) record(scope + (pivot.side === 'high' ? ' High' : ' Low'),
        pivot.next.index, pivot.side === 'high' ? -1 : 1, pivot.next.level);
    }
    if (swingPivot) {
      const { side, next, old } = swingPivot;
      if (side === 'high') trailingHigh = next;
      else trailingLow = next;
      trailingStart = next.index;
      const label = side === 'high' ? (old && next.level > old.level ? 'HH' : 'LH') : (old && next.level < old.level ? 'LL' : 'HL');
      record(label, next.index, side === 'high' ? -1 : 1, next.level);
      if (config.points) {
        plot('swing-point', { type: 'label', from: next.index, to: next.index, y: next.level,
          color: color('swing', side === 'low' ? 1 : -1), label, below: side === 'low', size: 'Small' });
      }
    }
    const eq = nextPivot(bars, i, Number(config.equalBars), equal);
    if (eq?.old && Math.abs(eq.old.level - eq.next.level) < Number(config.threshold) * atr) {
      const label = eq.side === 'high' ? 'EQH' : 'EQL';
      const item = record(label, eq.next.index, label === 'EQH' ? -1 : 1, eq.next.level);
      if (config.equal) plot(label, { type: 'line', from: eq.old.index, to: eq.next.index, y: eq.old.level, endY: eq.next.level,
        style: 'Dotted', label, color: color('swing', eq.side === 'high' ? -1 : 1), below: eq.side === 'low', size: String(config.equalSize) });
      if (config.equal) emit(item);
    }

    for (const [scope, state] of [['internal', internal], ['swing', swing]] as const) {
      const visible = config[scope] || config[scope + 'OB'] || (scope === 'internal' ? config.candles : config.extremes);
      for (const [side, direction] of [['high', 1], ['low', -1]] as const) {
        const pivot = state[side];
        const lastLevel = oldLevels[scope][side];
        if (!pivot || pivot.crossed || !before || lastLevel === undefined) continue;
        if (direction * (bar.close - pivot.level) <= 0 || direction * (before.close - lastLevel) > 0) continue;
        if (scope === 'internal') {
          if (!swing[side] || pivot.level === swing[side]?.level) continue;
          const confluence = bar.high - Math.max(bar.close, bar.open) - Math.min(bar.close, bar.open - bar.low);
          if (config.confluence && direction * confluence <= 0) continue;
        }
        const tag = state.bias === -direction ? 'CHoCH' : 'BOS';
        pivot.crossed = true;
        state.bias = direction;
        const type = (scope === 'internal' ? 'Internal ' : 'Swing ') + (direction === 1 ? 'Bullish ' : 'Bearish ') + tag;
        const change = record(type, pivot.index, direction, pivot.level);
        if (visible) emit(change);
        const filter = config[scope + (direction === 1 ? 'Bull' : 'Bear')];
        if (config[scope] && (filter === 'All' || filter === tag)) {
          plot(scope, { type: 'line', from: pivot.index, to: i, y: pivot.level, label: tag, below: direction < 0,
            color: color(scope, direction), size: String(config[scope + 'Size']), style: scope === 'internal' ? 'Dashed' : 'Solid' });
        }
        if (pivot.index < i) {
          let index = pivot.index;
          const list = direction === 1 ? lows : highs;
          for (let n = index + 1; n < i; n++) if (direction * list[n] < direction * list[index]) index = n;
          const item = zone(scope + (direction === 1 ? ' Bullish OB' : ' Bearish OB'), index, direction, highs[index], lows[index]);
          blocks[scope].unshift({ zone: item, high: highs[index], low: lows[index], direction });
        }
      }
      blocks[scope] = blocks[scope].filter(block => {
        const value = config.mitigation === 'Close' ? bar.close : block.direction === 1 ? bar.low : bar.high;
        const crossed = block.direction === 1 ? value < block.low : value > block.high;
        if (crossed) {
          const breakout = invalidate(block.zone);
          if (config[scope + 'OB']) emit(breakout);
        }
        return !crossed;
      });
    }

    if (gapSupported) {
      const sameFrame = gapFrame === timeframe;
      const key = sameFrame ? bar.time : periodKey(bar.time, gapFrame, timeframe, market, exchange);
      if (aggregate?.key !== key) gapPeriods++;
      if (aggregate && aggregate.key !== key) {
        if (!sameFrame && !aggregate.published && (!confirmedGapsOnly || market !== 'crypto')) {
          detectGap(aggregate, before?.status === 'final');
        }
        historical.push(aggregate);
        if (historical.length > 2) historical.shift();
        aggregate = undefined;
      }
      for (let n = gaps.length - 1; n >= 0; n--) {
        const gap = gaps[n];
        if (gap.direction === 1 ? bar.low < gap.bottom : bar.high > gap.top) {
          invalidate(gap.zone);
          gaps.splice(n, 1);
        }
      }
      const lastClose = Date.parse(bar.expected_close_at ?? '') / 1000;
      if (!aggregate) aggregate = { key, first: i, high: bar.high, low: bar.low, open: bar.open, close: bar.close,
        contiguous: market !== 'crypto' || sameFrame || bar.time === key, lastClose };
      else {
        aggregate.high = Math.max(aggregate.high, bar.high);
        aggregate.low = Math.min(aggregate.low, bar.low);
        aggregate.close = bar.close;
        aggregate.contiguous &&= market !== 'crypto' || bar.time === aggregate.lastClose;
        aggregate.lastClose = lastClose;
      }
      const close = knownPeriodClose(key, gapFrame, market);
      const completed = bar.status === 'final' && (close !== null ? lastClose === close
        : closesIntradayBucket(bar.time, lastClose, gapFrame, timeframe, market, exchange))
        && (!confirmedGapsOnly || aggregate.contiguous);
      if ((sameFrame && (!confirmedGapsOnly || bar.status === 'final')) || (!sameFrame && completed && !aggregate.published)) {
        detectGap(aggregate, bar.status === 'final');
        aggregate.published = true;
      }
    }

    // These are the exact levels used by collect(). Persist the first publication
    // index until a level changes, including across repeated forming updates.
    const prior = frames[i - 1];
    function extreme(pivot: Pivot | undefined, side: string, direction: number, old?: Observation) {
      if (!pivot) return;
      const type = (displayBias === direction ? 'Strong ' : 'Weak ') + side;
      return old?.type === type && old.origin === pivot.index ? old : observation(type, pivot.index, direction, pivot.level);
    }
    const high = extreme(displayHigh, 'High', -1, prior?.high);
    const low = extreme(displayLow, 'Low', 1, prior?.low);
    const ranges: Observation[] = [];
    if (high && low) {
      const spread = high.price - low.price;
      for (const [name, top, bottom, direction] of [
        ['Premium', high.price, high.price - spread * .05, -1],
        ['Equilibrium', low.price + spread * .525, low.price + spread * .475, bar.close < low.price + spread / 2 ? -1 : 1],
        ['Discount', low.price + spread * .05, low.price, 1],
      ] as const) {
        const old = prior?.ranges[ranges.length];
        ranges.push(old?.origin === displayStart && old.bounds?.[0] === bottom && old.bounds[1] === top
          ? old : observation(name, displayStart, direction, (top + bottom) / 2, [bottom, top]));
      }
    }
    const previous: Observation[] = [];
    for (const [name, interval, tag] of levelTypes) {
      const tracker = levels[name];
      const selected = timeframe !== interval ? tracker?.previous
        : previousSameTimeframeLevels ? tracker?.beforeLatest : tracker?.current;
      if (!selected) continue;
      for (const [from, side, suffix] of [[selected.high, 'high', 'H'], [selected.low, 'low', 'L']] as const) {
        const type = 'P' + tag + suffix;
        const old = prior?.previous.find(item => item.type === type);
        previous.push(old?.origin === from ? old : observation(type, from, side === 'high' ? -1 : 1, bars[from][side]));
      }
    }
    frames.push({ index: i, atr, internal: internal.bias, swing: swing.bias, high, low, ranges, observations, previous });
  }

  function collect(): SmcResult {
    const last = bars.length - 1;
    const native = {
      frames: frames.slice(), gapFrame, gapSupported, gapPeriods, gapReadyIndex,
      activeZones: [...gaps, ...blocks.internal, ...blocks.swing].map(item => item.zone),
    };
    if (options.headless || last < 0) return { ...native, drawings: [], events: events.slice(), colors: new Map() };
    const output = [...drawings, ...present.values()];
    const frame = frames[last];
    for (const scope of ['internal', 'swing'] as const) {
      if (!config[scope + 'OB']) continue;
      for (const block of blocks[scope].slice(0, Number(config[scope + 'Count']))) {
        const fill = mono ? color(scope, block.direction) + '33' : color(scope, block.direction, 'OB');
        output.push({ type: 'box', from: block.zone.origin, to: last, y: block.high, endY: block.low, color: fill,
          extend: true, ...availability(block.zone.origin, block.zone.index) });
      }
    }
    const pendingGap = config.gaps && !confirmedGapsOnly && gapSupported && gapFrame !== timeframe && aggregate && !aggregate.published
      ? gapCandidate(aggregate).gap : null;
    // Drawing limits never retire computational zones.
    const visibleGaps = config.gaps ? gaps.slice(0, 230) : [];
    for (const gap of pendingGap ? [pendingGap, ...visibleGaps] : visibleGaps) {
      const fill = mono ? color('swing', gap.direction) + '4d' : String(config[gap.direction === 1 ? 'bullGap' : 'bearGap']);
      const mid = (gap.top + gap.bottom) / 2;
      for (const [top, bottom] of [[gap.top, mid], [mid, gap.bottom]]) {
        output.push({ type: 'box', from: gap.from, to: gap.to, y: top, endY: bottom, color: fill,
          ...(gap.zone ? availability(gap.from, gap.zone.index) : {}) });
      }
    }
    if (config.extremes) {
      for (const pivot of [frame.high, frame.low]) {
        if (!pivot) continue;
        output.push({ type: 'line', from: pivot.origin, to: last + 20, y: pivot.price, color: color('swing', pivot.direction),
          label: pivot.type, below: pivot.direction === 1, size: 'Tiny', extend: true, ...availability(pivot.origin, pivot.index) });
      }
    }
    if (config.zones) {
      for (const range of frame.ranges) {
        const [bottom, top] = range.bounds!;
        const fill = mono && range.type !== 'Equilibrium' ? color('swing', range.direction) + 'ff'
          : String(config[range.type.toLowerCase()]);
        output.push({ type: 'box', from: range.origin, to: last, y: top, endY: bottom,
          color: configurableZoneOpacity && !mono ? fill : fill.slice(0, 7) + '33', label: range.type, ...availability(range.origin, range.index) });
      }
    }
    for (const point of frame.previous) {
      const name = point.type[1] === 'D' ? 'daily' : point.type[1] === 'W' ? 'weekly' : 'monthly';
      if (config[name]) output.push({ type: 'line', from: point.origin, to: last + 20, y: point.price,
        color: String(config[name + 'Color']), style: String(config[name + 'Style']), label: point.type,
        extend: true, ...availability(point.origin, point.index) });
    }
    const count = { line: 0, box: 0, label: 0 };
    const visibleEvents = pendingGap
      ? [...events, { type: gapName(pendingGap), time: bars[last].time, confirmed: false }]
      : [...events];
    return { ...native, drawings: output.reverse().filter(drawing => {
      if (count[drawing.type] >= 500 || (drawing.type !== 'label' && drawing.label && count.label >= 500)) return false;
      count[drawing.type]++;
      if (drawing.type !== 'label' && drawing.label) count.label++;
      return true;
    }).reverse(), events: visibleEvents, colors: new Map(colors) };
  }
  return (nextBars: readonly ReconciledCandle[], start: number, finalCount: number) => {
    bars = nextBars;
    for (let i = start; i < finalCount; i++) advance(i);
    if (finalCount === bars.length) return collect();

    // Pine rolls the mutable state back between updates of a forming bar.
    // Historical parsed extrema are append-only and can be truncated in place.
    const checkpoint = structuredClone({
      internal, swing, equal, blocks, events, drawings, present, gaps, historical,
      atr, trSum, rangeSum, trailingHigh, trailingLow, trailingStart,
      displayHigh, displayLow, displayStart, displayBias, aggregate, deltaSum, levels, gapPeriods, gapReadyIndex,
    });
    advance(finalCount);
    const result = collect();
    ({
      internal, swing, equal, blocks, events, drawings, present, gaps, historical,
      atr, trSum, rangeSum, trailingHigh, trailingLow, trailingStart,
      displayHigh, displayLow, displayStart, displayBias, aggregate, deltaSum, levels, gapPeriods, gapReadyIndex,
    } = checkpoint);
    frames.length = finalCount;
    highs.length = finalCount;
    lows.length = finalCount;
    colors.delete(bars[finalCount].time);
    return result;
  };
}

export function createSmcCalculator(config: Settings, timeframe: string, market?: Market, options: SmcOptions = {}) {
  let replay = createReplay(config, timeframe, market, options);
  let committed: readonly ReconciledCandle[] = [];
  return (bars: readonly ReconciledCandle[]): SmcResult => {
    const count = bars.length - (bars.at(-1)?.status === 'forming' ? 1 : 0);
    if (count < committed.length || committed.some((bar, i) => !sameOhlc(bar, bars[i]))) {
      replay = createReplay(config, timeframe, market, options);
      committed = [];
    }
    const result = replay(bars, committed.length, count);
    if (count !== committed.length) committed = bars.slice(0, count);
    return result;
  };
}

export function calculateSmc(bars: readonly ReconciledCandle[], config: Settings, timeframe: string, market?: Market): SmcResult {
  return createSmcCalculator(config, timeframe, market)(bars);
}


