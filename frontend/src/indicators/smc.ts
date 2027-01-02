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
interface Block { index: number; created: number; high: number; low: number; direction: number }
interface Gap { from: number; created?: number; to: number; top: number; bottom: number; direction: number }
interface PeriodLevels { key: number; high: number; low: number }
export interface SmcEvent { type: string; time: number; confirmed: boolean; originTime?: number; availableAt?: number }
export interface SmcResult { drawings: Drawing[]; events: SmcEvent[]; colors: Map<number, string> }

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

export interface Observation {
  type: string;
  origin: number;
  price: number;
  direction: number;
  bounds?: [number, number];
  created?: number;
  invalidated?: boolean;
}
export interface StructureFrame {
  index: number;
  internal: number;
  swing: number;
  displayBias: number;
  high?: Pick<Pivot, 'level' | 'index'>;
  low?: Pick<Pivot, 'level' | 'index'>;
  atr: number;
  observations: Observation[];
  previous: Record<string, number>;
}

interface SmcOptions {
  // Emit native transitions before applying any display retention or styling.
  observe?: (frame: StructureFrame) => void;
  developing?: boolean;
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
  let gaps: Gap[] = [];
  const highs: number[] = [];
  const lows: number[] = [];
  const mono = config.style === 'Monochrome';
  const color = (scope: string, direction: number, suffix = 'Color') =>
    mono ? (direction === 1 ? '#b2b5be' : '#5d606b') : String(config[scope + (direction === 1 ? 'Bull' : 'Bear') + suffix]);
  let activeIndex = 0;
  let observations: Observation[] = [];
  const observe = options.observe;
  function zone(type: string, origin: number, created: number, direction: number,
    a: number, b: number, invalidated = false) {
    if (observe) observations.push({ type, origin, created, direction, price: (a + b) / 2,
      bounds: [Math.min(a, b), Math.max(a, b)], invalidated });
  }
  function availability(from: number, index: number) {
    const availableAt = Date.parse(bars[index]?.expected_close_at ?? '') / 1000;
    return bars[index]?.status === 'final' && Number.isFinite(availableAt)
      ? { originTime: bars[from]?.time, availableAt } : {};
  }
  const plot = (group: string, base: Drawing) => {
    if (observe) return;
    const drawing = { ...base, ...availability(base.from, activeIndex) };
    if (config.mode === 'Present') present.set(group, drawing);
    else {
      drawings.push(drawing);
      if (drawings.length > 1000) drawings.shift();
    }
  };
  const emit = (type: string, i: number, confirmed = bars[i].status === 'final', origin = i) => {
    if (observe) return;
    events.push({ type, time: bars[i].time, confirmed, ...(confirmed ? availability(origin, i) : {}) });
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
  const gapEnabled = config.gaps && supportsGapTimeframe(gapFrame, timeframe, market, exchange);
  const levelTypes = ([['daily', '1d', 'D'], ['weekly', '1wk', 'W'], ['monthly', '1mo', 'M']] as const)
    .filter(([name, interval]) => config[name] && supportsGapTimeframe(interval, timeframe, market, exchange));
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
    return { delta: Math.abs(delta), gap };
  }

  function gapName(gap: Gap) {
    return gap.direction === 1 ? 'Bullish FVG' : 'Bearish FVG';
  }

  function detectGap(current: NonNullable<typeof aggregate>, index: number, confirmed: boolean) {
    const { delta, gap } = gapCandidate(current);
    deltaSum += delta;
    if (!gap) return;
    gaps.unshift({ ...gap, created: index });
    zone(gapName(gap), current.first, index, gap.direction, gap.bottom, gap.top);
    if (!observe && gaps.length > 230) gaps.pop();
    emit(gapName(gap), index, confirmed, current.first);
  }

  function advance(i: number) {
    activeIndex = i;
    if (observe) observations = [];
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
    if (config.candles) colors.set(bar.time, color('swing', internal.bias === 1 ? 1 : -1));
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
    if (observe) {
      for (const [scope, pivot] of [['Internal', internalPivot], ['Swing', swingPivot]] as const) {
        if (pivot) observations.push({ type: scope + (pivot.side === 'high' ? ' High' : ' Low'),
          origin: pivot.next.index, price: pivot.next.level, direction: pivot.side === 'high' ? -1 : 1 });
      }
    }
    if (swingPivot) {
      const { side, next, old } = swingPivot;
      if (side === 'high') trailingHigh = next;
      else trailingLow = next;
      trailingStart = next.index;
      if (config.points || observe) {
        const label = side === 'high' ? (old && next.level > old.level ? 'HH' : 'LH') : (old && next.level < old.level ? 'LL' : 'HL');
        if (observe) observations.push({ type: label, origin: next.index, price: next.level, direction: side === 'high' ? -1 : 1 });
        plot('swing-point', { type: 'label', from: next.index, to: next.index, y: next.level,
          color: color('swing', side === 'low' ? 1 : -1), label, below: side === 'low', size: 'Small' });
      }
    }
    const eq = config.equal ? nextPivot(bars, i, Number(config.equalBars), equal) : undefined;
    if (eq?.old && Math.abs(eq.old.level - eq.next.level) < Number(config.threshold) * atr) {
      const label = eq.side === 'high' ? 'EQH' : 'EQL';
      plot(label, { type: 'line', from: eq.old.index, to: eq.next.index, y: eq.old.level, endY: eq.next.level,
        style: 'Dotted', label, color: color('swing', eq.side === 'high' ? -1 : 1), below: eq.side === 'low', size: String(config.equalSize) });
      emit(label, i, undefined, eq.next.index);
      if (observe) observations.push({ type: label, origin: eq.next.index, price: eq.next.level, direction: label === 'EQH' ? -1 : 1 });
    }

    for (const [scope, state] of [['internal', internal], ['swing', swing]] as const) {
      if (!config[scope] && !config[scope + 'OB'] && !(scope === 'internal' ? config.candles : config.extremes)) continue;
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
        emit(type, i, undefined, pivot.index);
        if (observe) observations.push({ type, direction, price: pivot.level, origin: pivot.index });
        const filter = config[scope + (direction === 1 ? 'Bull' : 'Bear')];
        if (config[scope] && (filter === 'All' || filter === tag)) {
          plot(scope, { type: 'line', from: pivot.index, to: i, y: pivot.level, label: tag, below: direction < 0,
            color: color(scope, direction), size: String(config[scope + 'Size']), style: scope === 'internal' ? 'Dashed' : 'Solid' });
        }
        if (config[scope + 'OB'] && pivot.index < i) {
          let index = pivot.index;
          const list = direction === 1 ? lows : highs;
          for (let n = index + 1; n < i; n++) if (direction * list[n] < direction * list[index]) index = n;
          blocks[scope].unshift({ index, created: i, high: highs[index], low: lows[index], direction });
          zone(scope + (direction === 1 ? ' Bullish OB' : ' Bearish OB'), index, i, direction, highs[index], lows[index]);
          if (!observe && blocks[scope].length > 100) blocks[scope].pop();
        }
      }
      blocks[scope] = blocks[scope].filter(block => {
        const value = config.mitigation === 'Close' ? bar.close : block.direction === 1 ? bar.low : bar.high;
        const crossed = block.direction === 1 ? value < block.low : value > block.high;
        if (crossed) zone(scope + (block.direction === 1 ? ' Bullish OB' : ' Bearish OB'),
          block.index, block.created, block.direction, block.high, block.low, true);
        if (crossed) emit(scope + (block.direction === 1 ? ' Bullish OB Breakout' : ' Bearish OB Breakout'), i, undefined, block.index);
        return !crossed;
      });
    }

    if (gapEnabled) {
      const sameFrame = gapFrame === timeframe;
      const key = sameFrame ? bar.time : periodKey(bar.time, gapFrame, timeframe, market, exchange);
      if (aggregate && aggregate.key !== key) {
        if (!sameFrame && !aggregate.published && (!confirmedGapsOnly || market !== 'crypto')) {
          detectGap(aggregate, i, before?.status === 'final');
        }
        historical.push(aggregate);
        if (historical.length > 2) historical.shift();
        aggregate = undefined;
      }
      for (let n = gaps.length - 1; n >= 0; n--) {
        const gap = gaps[n];
        if (gap.direction === 1 ? bar.low < gap.bottom : bar.high > gap.top) {
          zone(gapName(gap), gap.from, gap.created!, gap.direction, gap.bottom, gap.top, true);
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
      if ((sameFrame && (!confirmedGapsOnly || options.developing || bar.status === 'final')) || (!sameFrame && completed && !aggregate.published)) {
        detectGap(aggregate, i, bar.status === 'final');
        aggregate.published = true;
      } else if (observe && options.developing && !sameFrame && bar.status === 'forming') {
        const pending = gapCandidate(aggregate).gap;
        if (pending) zone(gapName(pending), aggregate.first, i, pending.direction, pending.bottom, pending.top);
      }
    }
    if (observe) {
      const previous: Record<string, number> = {};
      for (const [name, , tag] of levelTypes) {
        const period = levels[name]?.previous;
        if (period) {
          previous['P' + tag + 'H'] = period.high;
          previous['P' + tag + 'L'] = period.low;
        }
      }
      observe({ index: i, atr, internal: internal.bias, swing: swing.bias, displayBias,
        high: displayHigh && { level: displayHigh.level, index: displayHigh.index },
        low: displayLow && { level: displayLow.level, index: displayLow.index }, observations, previous });
    }
  }

  function collect(): SmcResult {
    const last = bars.length - 1;
    if (observe || last < 0) return { drawings: [], events: [], colors: new Map() };
    const output = [...drawings, ...present.values()];
    for (const scope of ['internal', 'swing'] as const) {
      for (const block of blocks[scope].slice(0, Number(config[scope + 'Count']))) {
        const fill = mono ? color(scope, block.direction) + '33' : color(scope, block.direction, 'OB');
        output.push({ type: 'box', from: block.index, to: last, y: block.high, endY: block.low, color: fill, extend: true, ...availability(block.index, block.created) });
      }
    }
    const pendingGap = !confirmedGapsOnly && gapEnabled && gapFrame !== timeframe && aggregate && !aggregate.published ? gapCandidate(aggregate).gap : null;
    for (const gap of pendingGap ? [pendingGap, ...gaps] : gaps) {
      const fill = mono ? color('swing', gap.direction) + '4d' : String(config[gap.direction === 1 ? 'bullGap' : 'bearGap']);
      const mid = (gap.top + gap.bottom) / 2;
      for (const [top, bottom] of [[gap.top, mid], [mid, gap.bottom]]) {
        output.push({ type: 'box', from: gap.from, to: gap.to, y: top, endY: bottom, color: fill,
          ...(gap.created === undefined ? {} : availability(gap.from, gap.created)) });
      }
    }
    if (config.extremes) {
      for (const [pivot, side, direction] of [[displayHigh, 'High', -1], [displayLow, 'Low', 1]] as const) {
        if (!pivot) continue;
        output.push({ type: 'line', from: pivot.index, to: last + 20, y: pivot.level, color: color('swing', direction),
          label: (displayBias === direction ? 'Strong ' : 'Weak ') + side, below: direction === 1, size: 'Tiny', extend: true, ...availability(pivot.index, last) });
      }
    }
    if (config.zones && displayHigh && displayLow) {
      const high = displayHigh.level;
      const low = displayLow.level;
      const spread = high - low;
      for (const [name, top, bottom, fill] of [
        ['Premium', high, high - spread * .05, mono ? '#5d606bff' : String(config.premium)],
        ['Equilibrium', low + spread * .525, low + spread * .475, String(config.equilibrium)],
        ['Discount', low + spread * .05, low, mono ? '#b2b5beff' : String(config.discount)],
      ] as const) {
        output.push({ type: 'box', from: displayStart, to: last, y: top, endY: bottom, color: configurableZoneOpacity && !mono ? fill : fill.slice(0, 7) + '33', label: name, ...availability(displayStart, last) });
      }
    }
    for (const [name, interval, tag] of levelTypes) {
      const tracker = levels[name];
      const selected = timeframe !== interval ? tracker?.previous
        : previousSameTimeframeLevels ? tracker?.beforeLatest : tracker?.current;
      if (!selected) continue;
      const { high, low } = selected;
      for (const [from, side, suffix] of [[high, 'high', 'H'], [low, 'low', 'L']] as const) {
        output.push({ type: 'line', from, to: last + 20, y: bars[from][side],
          color: String(config[name + 'Color']), style: String(config[name + 'Style']), label: 'P' + tag + suffix, extend: true, ...availability(from, last) });
      }
    }
    const count = { line: 0, box: 0, label: 0 };
    const visibleEvents = pendingGap
      ? [...events, { type: gapName(pendingGap), time: bars[last].time, confirmed: false }]
      : [...events];
    return { drawings: output.reverse().filter(drawing => {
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
      displayHigh, displayLow, displayStart, displayBias, aggregate, deltaSum, levels,
    });
    advance(finalCount);
    const result = collect();
    ({
      internal, swing, equal, blocks, events, drawings, present, gaps, historical,
      atr, trSum, rangeSum, trailingHigh, trailingLow, trailingStart,
      displayHigh, displayLow, displayStart, displayBias, aggregate, deltaSum, levels,
    } = checkpoint);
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


