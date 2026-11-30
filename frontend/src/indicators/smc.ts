// © LuxAlgo. Pine v5 adaptation under CC BY-NC-SA 4.0.
// https://creativecommons.org/licenses/by-nc-sa/4.0/
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import { intervalSecondsFor } from '../components/charts/candleReconcile';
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
}
interface Pivot { level: number; index: number; crossed: boolean }
interface Structure { leg: 0 | 1; bias: number; high?: Pivot; low?: Pivot }
interface Block { index: number; high: number; low: number; direction: number }
interface Gap { from: number; to: number; top: number; bottom: number; direction: number }
export interface SmcEvent { type: string; time: number; confirmed: boolean }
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

const localClock = {
  global: new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }),
  india: new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }),
};

function periodKey(time: number, interval: string, chartInterval: string, market?: Market): number {
  const clock = market === 'global' || market === 'india' ? localClock[market] : null;
  const date = new Date(time * 1000);
  const parts = clock && duration(chartInterval) < 86400
    ? Object.fromEntries(clock.formatToParts(date).map(part => [part.type, Number(part.value)]))
    : { year: date.getUTCFullYear(), month: date.getUTCMonth() + 1, day: date.getUTCDate(), hour: date.getUTCHours(), minute: date.getUTCMinutes() };
  const day = Date.UTC(parts.year, parts.month - 1, parts.day) / 86400000;
  if (interval === '1mo') return Date.UTC(parts.year, parts.month - 1, 1) / 1000;
  if (interval === '1d') return day * 86400;
  if (interval === '3d') return Math.floor(day / 3) * 3 * 86400;
  if (interval === '1wk' || interval === '1w') return (day - ((day + 3) % 7)) * 86400;
  const seconds = intervalSecondsFor(interval) ?? 60;
  const anchor = market === 'global' ? 9 * 3600 + 30 * 60 : market === 'india' ? 9 * 3600 + 15 * 60 : 0;
  const local = parts.hour * 3600 + parts.minute * 60;
  return day * 86400 + anchor + Math.floor((local - anchor) / seconds) * seconds;
}

function duration(interval: string): number {
  return interval === '1mo' ? 31 * 86400 : intervalSecondsFor(interval) ?? 86400;
}

export function supportsGapTimeframe(gapFrame: string, chartFrame: string): boolean {
  if (gapFrame === 'Chart timeframe' || gapFrame === chartFrame) return true;
  const gap = duration(gapFrame);
  const chart = duration(chartFrame);
  if (gap < chart) return false;
  if (chart >= 86400 && chartFrame !== '1d') return false; // A weekly/3-day candle can straddle a calendar boundary.
  return gap >= 86400 || gap % chart === 0;
}

function createReplay(config: Settings, timeframe: string, market?: Market) {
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
  const plot = (group: string, drawing: Drawing) => {
    if (config.mode === 'Present') present.set(group, drawing);
    else {
      drawings.push(drawing);
      if (drawings.length > 1000) drawings.shift();
    }
  };
  const emit = (type: string, i: number, confirmed = bars[i].status === 'final') => {
    events.push({ type, time: bars[i].time, confirmed });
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
  const gapEnabled = config.gaps && supportsGapTimeframe(gapFrame, timeframe);
  let aggregate: { key: number; first: number; high: number; low: number; open: number; close: number } | undefined;
  let historical: NonNullable<typeof aggregate>[] = [];
  let deltaSum = 0;
  function gapCandidate(current: NonNullable<typeof aggregate>) {
    const previous = historical.at(-1);
    const earlier = historical.at(-2);
    if (!previous || !earlier || !current.first) return { delta: 0, gap: null };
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
    gaps.unshift(gap);
    if (gaps.length > 230) gaps.pop();
    emit(gapName(gap), index, confirmed);
  }

  function advance(i: number) {
    const bar = bars[i];
    const before = bars[i - 1];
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
    nextPivot(bars, i, 5, internal);
    if (swingPivot) {
      const { side, next, old } = swingPivot;
      if (side === 'high') trailingHigh = next;
      else trailingLow = next;
      trailingStart = next.index;
      if (config.points) {
        const label = side === 'high' ? (old && next.level > old.level ? 'HH' : 'LH') : (old && next.level < old.level ? 'LL' : 'HL');
        plot('swing-point', { type: 'label', from: next.index, to: next.index, y: next.level,
          color: color('swing', side === 'low' ? 1 : -1), label, below: side === 'low', size: 'Small' });
      }
    }
    const eq = config.equal ? nextPivot(bars, i, Number(config.equalBars), equal) : undefined;
    if (eq?.old && Math.abs(eq.old.level - eq.next.level) < Number(config.threshold) * atr) {
      const label = eq.side === 'high' ? 'EQH' : 'EQL';
      plot(label, { type: 'line', from: eq.old.index, to: eq.next.index, y: eq.old.level, endY: eq.next.level,
        style: 'Dotted', label, color: color('swing', eq.side === 'high' ? -1 : 1), below: eq.side === 'low', size: String(config.equalSize) });
      emit(label, i);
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
        emit((scope === 'internal' ? 'Internal ' : 'Swing ') + (direction === 1 ? 'Bullish ' : 'Bearish ') + tag, i);
        const filter = config[scope + (direction === 1 ? 'Bull' : 'Bear')];
        if (config[scope] && (filter === 'All' || filter === tag)) {
          plot(scope, { type: 'line', from: pivot.index, to: i, y: pivot.level, label: tag, below: direction < 0,
            color: color(scope, direction), size: String(config[scope + 'Size']), style: scope === 'internal' ? 'Dashed' : 'Solid' });
        }
        if (config[scope + 'OB'] && pivot.index < i) {
          let index = pivot.index;
          const list = direction === 1 ? lows : highs;
          for (let n = index + 1; n < i; n++) if (direction * list[n] < direction * list[index]) index = n;
          blocks[scope].unshift({ index, high: highs[index], low: lows[index], direction });
          if (blocks[scope].length > 100) blocks[scope].pop();
        }
      }
      blocks[scope] = blocks[scope].filter(block => {
        const value = config.mitigation === 'Close' ? bar.close : block.direction === 1 ? bar.low : bar.high;
        const crossed = block.direction === 1 ? value < block.low : value > block.high;
        if (crossed) emit(scope + (block.direction === 1 ? ' Bullish OB Breakout' : ' Bearish OB Breakout'), i);
        return !crossed;
      });
    }

    if (gapEnabled) {
      for (let n = gaps.length - 1; n >= 0; n--) {
        const gap = gaps[n];
        if (gap.direction === 1 ? bar.low < gap.bottom : bar.high > gap.top) gaps.splice(n, 1);
      }
      const sameFrame = gapFrame === timeframe;
      const key = sameFrame ? bar.time : periodKey(bar.time, gapFrame, timeframe, market);
      if (aggregate && aggregate.key !== key) {
        if (!sameFrame) detectGap(aggregate, i, before?.status === 'final');
        historical.push(aggregate);
        if (historical.length > 2) historical.shift();
        aggregate = undefined;
      }
      if (!aggregate) aggregate = { key, first: i, high: bar.high, low: bar.low, open: bar.open, close: bar.close };
      else {
        aggregate.high = Math.max(aggregate.high, bar.high);
        aggregate.low = Math.min(aggregate.low, bar.low);
        aggregate.close = bar.close;
      }
      if (sameFrame) detectGap(aggregate, i, bar.status === 'final');
    }
  }

  function collect(): SmcResult {
    const last = bars.length - 1;
    if (last < 0) return { drawings: [], events: [], colors: new Map() };
    const output = [...drawings, ...present.values()];
    for (const scope of ['internal', 'swing'] as const) {
      for (const block of blocks[scope].slice(0, Number(config[scope + 'Count']))) {
        const fill = mono ? color(scope, block.direction) + '33' : color(scope, block.direction, 'OB');
        output.push({ type: 'box', from: block.index, to: last, y: block.high, endY: block.low, color: fill, extend: true });
      }
    }
    const pendingGap = gapEnabled && gapFrame !== timeframe && aggregate ? gapCandidate(aggregate).gap : null;
    for (const gap of pendingGap ? [pendingGap, ...gaps] : gaps) {
      const fill = mono ? color('swing', gap.direction) + '4d' : String(config[gap.direction === 1 ? 'bullGap' : 'bearGap']);
      const mid = (gap.top + gap.bottom) / 2;
      for (const [top, bottom] of [[gap.top, mid], [mid, gap.bottom]]) {
        output.push({ type: 'box', from: gap.from, to: gap.to, y: top, endY: bottom, color: fill });
      }
    }
    if (config.extremes) {
      for (const [pivot, side, direction] of [[displayHigh, 'High', -1], [displayLow, 'Low', 1]] as const) {
        if (!pivot) continue;
        output.push({ type: 'line', from: pivot.index, to: last + 20, y: pivot.level, color: color('swing', direction),
          label: (displayBias === direction ? 'Strong ' : 'Weak ') + side, below: direction === 1, size: 'Tiny', extend: true });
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
        output.push({ type: 'box', from: displayStart, to: last, y: top, endY: bottom, color: fill.slice(0, 7) + '33', label: name });
      }
    }
    for (const [name, interval, tag] of [['daily', '1d', 'D'], ['weekly', '1wk', 'W'], ['monthly', '1mo', 'M']]) {
      if (!config[name] || !supportsGapTimeframe(interval, timeframe)) continue;
      let right = last;
      if (timeframe !== interval) {
        const current = periodKey(bars[last].time, interval, timeframe, market);
        while (right >= 0 && periodKey(bars[right].time, interval, timeframe, market) === current) right--;
      }
      if (right < 0) continue;
      const previous = periodKey(bars[right].time, interval, timeframe, market);
      let high = right;
      let low = right;
      for (let i = right; i >= 0 && periodKey(bars[i].time, interval, timeframe, market) === previous; i--) {
        if (bars[i].high >= bars[high].high) high = i;
        if (bars[i].low <= bars[low].low) low = i;
      }
      for (const [from, side, suffix] of [[high, 'high', 'H'], [low, 'low', 'L']] as const) {
        output.push({ type: 'line', from, to: last + 20, y: bars[from][side],
          color: String(config[name + 'Color']), style: String(config[name + 'Style']), label: 'P' + tag + suffix, extend: true });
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
      displayHigh, displayLow, displayStart, displayBias, aggregate, deltaSum,
    });
    advance(finalCount);
    const result = collect();
    ({
      internal, swing, equal, blocks, events, drawings, present, gaps, historical,
      atr, trSum, rangeSum, trailingHigh, trailingLow, trailingStart,
      displayHigh, displayLow, displayStart, displayBias, aggregate, deltaSum,
    } = checkpoint);
    highs.length = finalCount;
    lows.length = finalCount;
    colors.delete(bars[finalCount].time);
    return result;
  };
}

export function createSmcCalculator(config: Settings, timeframe: string, market?: Market) {
  let replay = createReplay(config, timeframe, market);
  let committed: readonly ReconciledCandle[] = [];
  return (bars: readonly ReconciledCandle[]): SmcResult => {
    const count = bars.length - (bars.at(-1)?.status === 'forming' ? 1 : 0);
    if (count < committed.length || committed.some((bar, i) => {
      const next = bars[i];
      return !next || bar.time !== next.time || bar.open !== next.open || bar.high !== next.high
        || bar.low !== next.low || bar.close !== next.close || bar.status !== next.status;
    })) {
      replay = createReplay(config, timeframe, market);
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


