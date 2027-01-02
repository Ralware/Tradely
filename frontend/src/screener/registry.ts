import { distance, overlap, type Snapshot, type Level } from './snapshot';
import { compactTimeframe } from '../utils/timeframes';

export const selections = [
  'Nearest',
  'Newest',
  'Oldest',
  'Largest',
  'Smallest',
  'Least filled',
  'Most filled',
  'Any',
  'All',
] as const;
export const comparisons = ['≥', '>', '≤', '<', '=', 'Between', 'Outside'] as const;
export const units = ['%', 'ATR', 'Price'] as const;
export interface Rule {
  id: string;
  enabled: boolean;
  feature: string;
  frame: string;
  op: string;
  compare: (typeof comparisons)[number];
  a: number;
  b: number;
  lookback: number;
  unit: (typeof units)[number];
  pick: (typeof selections)[number];
  weight: number;
  required: boolean;
}
export interface Group {
  id: string;
  enabled: boolean;
  logic: 'AND' | 'OR' | 'NOT';
  children: (Group | Rule)[];
}
export interface Result {
  ok: boolean | null;
  text: string;
  value?: number;
  age?: number;
  distance?: number;
  zone?: Level;
  originAge?: number;
  relation?: string;
  firstTouch?: number;
  lastTouch?: number;
  invalidatedAt?: number;
  invalidationConfirmedAt?: number | null;
  count?: number;
  frame: string;
  sourceFrame?: string;
  reading?: { id: string; time: number; confirmationTime: number | null; price: number };
}
const eventOps = [
  'Within',
  'Latest',
  'Exactly',
  'Older than',
  'Age range',
  'Min occurrences',
  'Max occurrences',
  'Exists',
  'Absent',
];
const stateOps = ['Active', 'Inactive', 'At least', 'At most', 'Changed within', 'Duration range'];
const levelOps = [
  'Present',
  'Distance',
  'Above price',
  'Below price',
  'Inside',
  'At boundary',
  'Approaching',
  'Price level',
  'Origin age',
  'Confirmation age',
  'Last interaction',
];
const zoneOps = [
  ...levelOps,
  'Width',
  'Midpoint',
  'Midpoint distance',
  'Untouched',
  'Partial',
  'Fully touched',
  'Penetration %',
  'Retests',
  'Retest age',
  'Overlapping',
  'With FVG',
  'With OB',
  'With structure',
  'Opposite bias',
  'Internal + swing OB',
];
const measure = [
  'Distance',
  'Price level',
  'Origin age',
  'Confirmation age',
  'Last interaction',
  'Width',
  'Midpoint',
  'Midpoint distance',
  'Penetration %',
  'Retests',
  'Retest age',
  'Value',
];
export const numeric = (op: string) => measure.includes(op);
export const unitOp = (op: string) => ['Distance', 'Midpoint distance', 'Width'].includes(op);
export const rangeOp = (r: Rule) =>
  ['Age range', 'Duration range'].includes(r.op) || (numeric(r.op) && ['Between', 'Outside'].includes(r.compare));
export const needsA = (op: string) =>
  numeric(op) ||
  [
    'Within',
    'Exactly',
    'Older than',
    'Age range',
    'Min occurrences',
    'Max occurrences',
    'At least',
    'At most',
    'Changed within',
    'Duration range',
  ].includes(op);
type Kind = 'event' | 'state' | 'level' | 'zone' | 'number';
type Reading = Omit<Result, 'frame'>;
export interface Definition {
  key: string;
  name: string;
  category: string;
  source: string;
  description: string;
  kind: Kind;
  ops: string[];
  units: readonly string[];
  requiredData: string;
  timeframe: 'condition' | 'condition and FVG source';
  parameters: (r: Rule) => string[];
  format: (d: Result) => string;
  sortValue: (d: Result) => number | undefined;
  warmup: (s: Snapshot) => number;
  evaluate: (s: Snapshot, r: Rule) => Result;
}
export const registry = new Map<string, Definition>();
export const fmt = (n: number) => (Number.isFinite(n) ? Number(n.toPrecision(7)).toString() : 'Unavailable');
export const ago = (n: number) => (n === 0 ? 'on latest candle' : n + ' candle' + (n === 1 ? '' : 's') + ' ago');
const span = (n: number) => n + ' candle' + (n === 1 ? '' : 's');
const unknown = (text = 'Insufficient data'): Reading => ({ ok: null, text });
function compare(n: number, r: Rule) {
  switch (r.compare) {
    case '>':
      return n > r.a;
    case '<':
      return n < r.a;
    case '≥':
      return n >= r.a;
    case '≤':
      return n <= r.a;
    case '=':
      return Math.abs(n - r.a) <= 1e-10 * Math.max(1, Math.abs(n), Math.abs(r.a));
    case 'Between':
      return n >= r.a && n <= r.b;
    case 'Outside':
      return n < r.a || n > r.b;
  }
}
function scale(value: number, s: Snapshot, r: Rule) {
  return r.unit === 'Price'
    ? value
    : r.unit === 'ATR'
      ? s.atr > 0
        ? value / s.atr
        : NaN
      : s.price > 0
        ? (100 * value) / s.price
        : NaN;
}
export function describe(s: Snapshot, z: Level) {
  const age = s.index - z.index,
    absolute = distance(s.price, z),
    pct = (100 * absolute) / s.price;
  const relation =
    z.low === s.price || z.high === s.price
      ? 'Touching boundary'
      : z.low > s.price
        ? 'above price'
        : z.high < s.price
          ? 'below price'
          : 'Inside';
  const text = absolute
    ? (Number.isFinite(pct) ? Number(pct.toPrecision(3)) + '% ' : fmt(absolute) + ' units ') + relation
    : relation;
  const time = (i?: number) => (i === undefined ? undefined : s.bars[i].time);
  return {
    zone: z,
    age,
    originAge: s.index - z.origin,
    distance: Number.isFinite(pct) ? pct : undefined,
    relation,
    firstTouch: time(z.first),
    lastTouch: time(z.lastContact),
    invalidatedAt: time(z.invalid),
    invalidationConfirmedAt: z.invalidationConfirmedAt,
    text,
  };
}
function eventResult(s: Snapshot, r: Rule, list: Level[], activeOnly: boolean): Reading {
  const counting = r.op.endsWith('occurrences');
  if (counting && r.lookback > s.bars.length) return unknown();
  const count = counting ? list.filter((z) => s.index - z.index < r.lookback).length : list.length;
  const inWindow = (age: number) => {
    switch (r.op) {
      case 'Latest': return age === 0;
      case 'Within': return age <= r.a;
      case 'Exactly': return age === r.a;
      case 'Older than': return age > r.a;
      case 'Age range': return age >= r.a && age <= r.b;
      default: return true;
    }
  };
  let latest = list.at(-1);
  // A newer event must not mask an older candidate inside an explicit window.
  if (r.op === 'Exactly' || r.op === 'Age range' || (activeOnly && r.op === 'Older than')) {
    for (let i = list.length - 1; i >= 0; i--) {
      if (inWindow(s.index - list[i].index)) {
        latest = list[i];
        break;
      }
    }
  }
  const age = latest ? s.index - latest.index : Infinity;
  const ok = r.op === 'Absent' ? !latest
    : r.op === 'Min occurrences' ? count >= r.a
    : r.op === 'Max occurrences' ? count <= r.a
    : !!latest && inWindow(age);
  if (
    !activeOnly && !latest &&
    (r.op === 'Within' || r.op === 'Exactly' || r.op === 'Age range') &&
    (r.op === 'Age range' ? r.b : r.a) >= s.bars.length
  )
    return unknown();
  const data = latest ? describe(s, latest) : undefined;
  const verb = /FVG$| OB$/.test(r.feature) || r.feature.endsWith(' formation')
    ? 'Formed'
    : /^(HH|LH|HL|LL|EQH|EQL|Swing High|Swing Low|Internal High|Internal Low)$/.test(r.feature)
      ? 'Confirmed'
      : r.feature.endsWith('retest')
        ? 'Retested'
        : r.feature.endsWith('entry')
          ? 'Entered'
          : 'Detected';
  return {
    ...data,
    ok,
    count,
    value: counting ? count : data?.age,
    text: counting ? count + ' in ' + span(r.lookback) : latest
      ? verb + ' ' + ago(age) + (r.feature.endsWith(' formation') && latest.invalid != null ? ' · Invalidated' : '')
      : 'Not detected',
  };
}
function stateResult(s: Snapshot, r: Rule, name: string): Reading {
  const v = s.signals.get(r.feature);
  if (!v) return unknown();
  const n = s.index - v.since + 1;
  const ok =
    r.op === 'Inactive'
      ? !v.on
      : r.op === 'Changed within'
        ? v.since > v.known && n - 1 <= r.a
        : v.on &&
          (r.op === 'At least'
            ? n >= r.a
            : r.op === 'At most'
              ? n <= r.a
              : r.op === 'Duration range'
                ? n >= r.a && n <= r.b
                : true);
  const action = /trend/.test(name)
    ? name.split(' ')[1]
    : /Rising|Falling/.test(name)
      ? name.split(' ')[1]
      : /^(Positive|Negative|Zero) momentum/.test(name)
        ? name.split(' ')[0]
        : 'Active';
  const zone = s.levels.get(r.feature);
  const extra = zone ? describe(s, zone) : {};
  return {
    ...extra,
    ok,
    age: n - 1,
    value: n,
    text: (v.on ? action[0].toUpperCase() + action.slice(1) : 'Inactive') + ' for ' + span(n),
  };
}
function levelResult(s: Snapshot, r: Rule, z: Level): Reading {
  const d = describe(s, z),
    p = s.price,
    w = z.high - z.low,
    mid = (z.low + z.high) / 2,
    dist = distance(p, z);
  const metric: Record<string, number> = {
    Distance: scale(dist, s, r),
    Width: scale(w, s, r),
    'Midpoint distance': scale(Math.abs(p - mid), s, r),
    Midpoint: mid,
    'Price level': mid,
    'Origin age': d.originAge,
    'Confirmation age': d.age,
    'Penetration %': w ? z.penetration : NaN,
    Retests: z.tests,
    'Retest age': s.index - (z.latest ?? NaN),
    'Last interaction': s.index - (z.lastContact ?? NaN),
  };
  const value = metric[r.op] ?? d.distance;
  if (numeric(r.op) && !Number.isFinite(value))
    return /age|interaction/.test(r.op)
      ? { ...d, ok: false, text: 'Not detected' }
      : unknown('Measurement unavailable');
  const active = () =>
    s.activeZones.filter(
      (x) =>
        overlap(z, x) &&
        (r.feature === 'Support' ? x.direction === 1 : r.feature === 'Resistance' ? x.direction === -1 : true)
    );
  const test: Record<string, () => boolean> = {
    Present: () => true,
    'Above price': () => z.low > p,
    'Below price': () => z.high < p,
    Inside: () => !dist,
    'At boundary': () => p === z.low || p === z.high,
    Approaching: () => dist > 0 && dist < distance(s.bars[s.index - 1]?.close, z),
    Untouched: () => !z.tests,
    Partial: () => z.penetration > 0 && z.penetration < 100,
    'Fully touched': () => z.penetration === 100,
    Overlapping: () => active().some((x) => x.type.endsWith(z.type.endsWith('FVG') ? 'FVG' : 'OB')),
    'With FVG': () => active().some((x) => x.type.endsWith('FVG')),
    'With OB': () => active().some((x) => x.type.endsWith('OB')),
    'With structure': () => [...s.levels.values()].some((x) => overlap(z, x)),
    'Opposite bias': () => active().some((x) => x.direction === -z.direction),
    'Internal + swing OB': () =>
      active().some((x) => x.type.endsWith('OB') && x.type.split(' ')[0] !== z.type.split(' ')[0]),
    'Multiple levels': () => (r.feature === 'Support' ? s.support : s.resistance).some((x) => overlap(z, x)),
  };
  const ok = numeric(r.op) ? compare(value!, r) : test[r.op]();
  const suffix = unitOp(r.op) ? ' ' + r.unit : '';
  let text = d.text;
  if (numeric(r.op) && !(r.op === 'Distance' && r.unit === '%'))
    text = r.op + ' ' + fmt(value!) + suffix + ' · ' + text;
  if (z.type.endsWith('OB') || z.type.endsWith('FVG')) {
    text =
      'Formed ' +
      ago(d.age) +
      ' · ' +
      (w ? fmt(z.penetration) + '% ' + (z.type.endsWith('OB') ? 'penetrated' : 'filled') : 'Zero width') +
      ' · ' +
      (z.invalid == null ? 'Active' : 'Invalidated') +
      ' · ' +
      text +
      ' · ' +
      z.tests +
      (z.tests === 1 ? ' retest' : ' retests');
  }
  if (['Support', 'Resistance', 'Next Support', 'Next Resistance'].includes(r.feature)) text += ' · ' + z.type;
  if (r.op === 'Retest age' && z.latest !== undefined) text = 'Retested ' + ago(s.index - z.latest) + ' · ' + d.text;
  return { ...d, ok, value, text };
}
function select(s: Snapshot, r: Rule, list: Level[]): Reading {
  if (!list.length) return { ok: false, text: 'Not detected' };
  const rank = (z: Level) =>
    ({
      Nearest: distance(s.price, z),
      Newest: -z.index,
      Oldest: z.index,
      Largest: z.low - z.high,
      Smallest: z.high - z.low,
      'Least filled': z.penetration,
      'Most filled': -z.penetration,
      Any: 0,
      All: 0,
    })[r.pick];
  if (r.pick !== 'Any' && r.pick !== 'All')
    return levelResult(
      s,
      r,
      list.reduce((a, b) => (rank(a) <= rank(b) ? a : b))
    );
  const want = r.pick === 'Any';
  let result: Reading | undefined;
  for (const z of list) {
    const d = levelResult(s, r, z);
    if (d.ok === want) return d;
    if (result?.ok !== null) result = d;
  }
  return result!;
}

type Options = {
  name?: string;
  derived?: boolean;
  ops?: string[];
  min?: (s: Snapshot) => number;
  activeOnly?: boolean;
  events?: (s: Snapshot) => Level[];
  levels?: (s: Snapshot) => Level[];
  value?: (s: Snapshot, r: Rule) => number | undefined;
  description?: string;
};
function register(category: string, key: string, kind: Kind, opt: Options = {}) {
  const name = opt.name ?? key;
  const ops = opt.ops ?? { state: stateOps, event: eventOps, number: ['Value'], level: levelOps, zone: zoneOps }[kind];
  const source = opt.derived
    ? 'Derived'
    : category === 'Momentum' || category === 'Squeeze'
      ? 'LazyBear'
      : category === 'SuperTrend'
        ? 'SuperTrend'
        : 'SMC';
  const warmup =
    opt.min ??
    ((s: Snapshot) =>
      category === 'Equal levels'
        ? 200
        : category === 'Swing structure' || category === 'Range'
          ? Number(s.config.superview_smc_v1.swingLength) + 1
          : category === 'Momentum'
            ? 2 * Number(s.config.superview_squeeze_v1.kcLength) - 1
            : category === 'Squeeze'
              ? Math.max(
                  Number(s.config.superview_squeeze_v1.bbLength),
                  Number(s.config.superview_squeeze_v1.kcLength) + Number(s.config.superview_squeeze_v1.trueRange)
                )
              : category === 'Fair value gaps'
                ? 3
                : category === 'Internal structure'
                  ? 6
                  : 1);
  function read(s: Snapshot, r: Rule): Reading {
    if (s.bars.length < warmup(s)) return unknown();
    if ((category === 'Fair value gaps' || r.op === 'With FVG') && !s.gapReady)
      return unknown('Unsupported FVG source');
    if ((category === 'Fair value gaps' || r.op === 'With FVG') && s.gapPeriods < 3) return unknown();
    if (category === 'SuperTrend' && !s.signals.has('SuperTrend bullish')) return unknown('SuperTrend unavailable');
    if (category === 'Extremes' && !s.native.high && !s.native.low) return unknown();
    if (category === 'Range' && !s.native.ranges.length) return unknown();
    if (
      category === 'Equal levels' &&
      kind === 'event' &&
      !['EQH', 'EQL'].includes(key) &&
      !s.events.has(key.split(' ')[0])
    )
      return unknown('No confirmed equal level');
    if (category === 'Previous periods' && !s.levels.has(key.split(' ')[0]))
      return unknown('Previous period unavailable');
    if (kind === 'event') {
      const found = opt.events?.(s) ?? s.events.get(key) ?? [];
      if (
        !found.length &&
        s.bars.length < warmup(s) + (key.includes('divergence') ? Number(s.config.superview_smc_v1.swingLength) : 0)
      )
        return unknown();
      return eventResult(s, r, found, !!opt.activeOnly);
    }
    if (kind === 'state') return stateResult(s, r, name);
    if (kind === 'number') {
      const n = opt.value ? opt.value(s, r) : s.values.get(key);
      return n == null || !Number.isFinite(n) ? unknown() : { ok: compare(n, r), text: name + ' ' + fmt(n), value: n };
    }
    if (opt.levels) {
      const levels = opt.levels(s);
      if (!levels.length && category === 'Structural candidates' && (!s.native.high || !s.native.low))
        return unknown('Insufficient structural data');
      return select(s, r, levels);
    }
    const z = s.levels.get(key);
    return z ? levelResult(s, r, z) : unknown('Level unavailable');
  }
  if (registry.has(key)) throw Error('Duplicate feature ' + key);
  registry.set(key, {
    key,
    name,
    category,
    kind,
    ops,
    timeframe: category === 'Fair value gaps' ? 'condition and FVG source' : 'condition',
    format: (d) => d.text,
    sortValue: (d) => d.value,
    parameters: (r) => [
      'frame',
      'op',
      ...(numeric(r.op) ? ['compare'] : []),
      ...(unitOp(r.op) ? ['unit'] : []),
      ...(needsA(r.op) ? ['a'] : []),
      ...(rangeOp(r) ? ['b'] : []),
      ...(r.op.endsWith('occurrences') || key === 'Relative strength' ? ['lookback'] : []),
      ...(kind === 'zone' || key === 'Support' || key === 'Resistance' ? ['pick'] : []),
    ],
    units: ops.some(unitOp) ? units : [],
    source,
    warmup,
    requiredData: 'OHLCV · ' + category,
    description: opt.description ?? [category, source, kind].join(' · '),
    evaluate(s, r) {
      const result = read(s, r);
      // States and values have a candle reading, not a fabricated structure event.
      const bar = s.bars[kind === 'state' ? s.signals.get(key)?.since ?? s.index : s.index];
      const reading = !result.zone && result.ok !== null && (kind === 'state' || kind === 'number') ? {
        id: [s.instrument.instrument_id, s.frame, key, bar.time].join('/'),
        time: bar.time, price: bar.close,
        confirmationTime: bar.status === 'final' ? Date.parse(bar.expected_close_at!) / 1000 : null,
      } : undefined;
      const sourceFrame =
        (category === 'Fair value gaps' || result.zone?.type.endsWith('FVG') || r.op === 'With FVG') &&
        s.gapFrame !== s.frame
          ? s.gapFrame
          : undefined;
      return {
        ...result,
        reading,
        frame: s.frame,
        sourceFrame,
        text:
          result.text +
          ' · ' +
          compactTimeframe(s.frame) +
          (sourceFrame ? ' · Source ' + compactTimeframe(sourceFrame) : ''),
      };
    },
  });
}
for (const scope of ['Internal', 'Swing']) {
  const cat = scope + ' structure';
  for (const side of ['High', 'Low']) {
    const key = scope + ' ' + side;
    register(cat, key, 'event', { name: key + ' pivot' });
    register(cat, 'Latest ' + key, 'level', { levels: (s) => (s.levels.has(key) ? [s.levels.get(key)!] : []) });
  }
  for (const bias of ['bullish', 'bearish', 'neutral']) register(cat, scope + ' ' + bias + ' trend', 'state');
  register(cat, scope + ' trend duration', 'number', { derived: true });
  register(cat, scope + ' breakout', 'event', {
    derived: true,
    events: (s) =>
      [...s.events]
        .filter(([k]) => k.startsWith(scope) && / BOS$| CHoCH$/.test(k))
        .flatMap(([, v]) => v)
        .sort((a, b) => a.index - b.index),
  });
  for (const side of ['Bullish', 'Bearish'])
    for (const tag of ['BOS', 'CHoCH']) register(cat, scope + ' ' + side + ' ' + tag, 'event');
}
for (const name of ['Structure alignment', 'Structure disagreement'])
  register('Swing structure', name, 'state', { derived: true });
for (const [key, name] of Object.entries({ HH: 'Higher high', HL: 'Higher low', LH: 'Lower high', LL: 'Lower low' }))
  register('Swing structure', key, 'event', { name: name + ' (' + key + ')' });
for (const side of ['Bullish', 'Bearish']) {
  for (const key of [side + ' FVG', 'internal ' + side + ' OB', 'swing ' + side + ' OB']) {
    const gap = key.endsWith('FVG'),
      cat = gap ? 'Fair value gaps' : 'Order blocks';
    const label = key[0].toUpperCase() + key.slice(1).replace(' OB', ' Order Block');
    const active = (s: Snapshot) => s.activeZones.filter((z) => z.type === key);
    const min = (s: Snapshot) => (gap ? 3 : Number(s.config.superview_smc_v1.swingLength) + 1);
    register(cat, key, 'event', {
      name: label, min, events: active, activeOnly: true,
      description: 'Active zones only · age since confirmation',
    });
    register(cat, key + ' formation', 'event', {
      name: label + ' formation', min, events: (s) => s.events.get(key) ?? [],
      description: 'Historical formations · includes invalidated zones',
    });
    register(cat, 'Active ' + key, 'zone', {
      name: 'Active ' + label,
      levels: active,
      min,
      ops: gap ? zoneOps.filter((x) => x !== 'Internal + swing OB') : zoneOps,
    });
    register(cat, 'Invalidated ' + key, 'zone', {
      name: 'Invalidated ' + label,
      min,
      levels: (s) => s.zones.filter((z) => z.type === key && z.invalid != null),
      ops: zoneOps.slice(0, zoneOps.indexOf('Overlapping')),
    });
    register(cat, key + ' count', 'number', {
      name: 'Active ' + label + ' count',
      derived: true,
      min,
      value: (s) => active(s).length,
    });
    register(cat, key + (gap ? ' Invalidation' : ' Breakout'), 'event', {
      name: label + (gap ? ' invalidation' : ' breakout'),
      min,
    });
    register(cat, key + ' retest', 'event', {
      name: label + ' retest',
      derived: true,
      min,
      events: (s) =>
        s.zones
          .filter((z) => z.type === key)
          .flatMap((z) =>
            z.interactions.map((i) => ({
              ...z,
              id: z.id + '/retest/' + s.bars[i].time,
              index: i,
              formationTime: s.bars[i].time,
              confirmationTime: s.bars[i].status === 'final' ? Date.parse(s.bars[i].expected_close_at!) / 1000 : null,
              availableAt:
                s.bars[i].status === 'final'
                  ? Date.parse(s.bars[i].expected_close_at!) / 1000 + ((z.availableAt ?? 0) - (z.confirmationTime ?? 0))
                  : null,
            }))
          )
          .sort((a, b) => a.index - b.index),
    });
  }
}
for (const key of [
  'EQH',
  'EQL',
  'Strong High',
  'Strong Low',
  'Weak High',
  'Weak Low',
  'PDH',
  'PDL',
  'PWH',
  'PWL',
  'PMH',
  'PML',
  'Support',
  'Resistance',
]) {
  const eq = key.startsWith('EQ'),
    sr = ['Support', 'Resistance'].includes(key);
  const cat = eq
    ? 'Equal levels'
    : sr
      ? 'Structural candidates'
      : key.startsWith('P')
        ? 'Previous periods'
        : 'Extremes';
  if (eq) register(cat, key, 'event', { name: key === 'EQH' ? 'Equal highs (EQH)' : 'Equal lows (EQL)' });
  register(
    cat,
    eq ? 'Latest ' + key : key,
    'level',
    sr
      ? {
          derived: true,
          levels: (s) => (key === 'Support' ? s.support : s.resistance),
          ops: [...levelOps, 'Multiple levels', 'With FVG', 'With OB'],
          description: 'Derived structural candidate · no guarantee of strength',
        }
      : eq
        ? { levels: (s) => (s.levels.has(key) ? [s.levels.get(key)!] : []) }
        : {}
  );
  for (const action of ['touch', 'breakout', 'retest', 'rejection', 'sweep'])
    register(cat, key + ' ' + action, 'event', {
      derived: true,
      name: key === 'Support' && action === 'breakout' ? 'Support breakdown' : key + ' ' + action,
    });
}
for (const name of ['Support', 'Resistance']) {
  register('Structural candidates', 'Next ' + name, 'level', {
    derived: true,
    name: 'Room to next ' + name.toLowerCase(),
    ops: ['Distance'],
    levels: (s) => (name === 'Support' ? s.support : s.resistance).filter((z) => distance(s.price, z) > 0).slice(0, 1),
  });
}
for (const name of ['Premium', 'Discount', 'Equilibrium']) {
  register('Range', name, 'state', { name: 'Inside ' + name });
  register('Range', name + ' boundary', 'level', {
    name: name + ' zone',
    levels: (s) => (s.levels.has(name) ? [s.levels.get(name)!] : []),
  });
  for (const action of ['entry', 'exit']) register('Range', name + ' ' + action, 'event', { derived: true });
}
for (const name of ['Above equilibrium', 'Below equilibrium', 'Upper half', 'Lower half'])
  register('Range', name, 'state', { derived: true });
register('Range', 'Swing percentile', 'number', { derived: true });
for (const key of [
  'positiveRising',
  'positiveFalling',
  'negativeRising',
  'negativeFalling',
  'squeezeOn',
  'squeezeOff',
  'noSqueeze',
]) {
  const name = key[0].toUpperCase() + key.slice(1).replace(/([A-Z])/g, ' $1');
  const squeeze = /squeeze/i.test(key);
  register(squeeze ? 'Squeeze' : 'Momentum', key, 'state', { name: name + (squeeze ? '' : ' Momentum') });
}
for (const key of [
  'Positive momentum',
  'Negative momentum',
  'Zero momentum',
  'Momentum rising',
  'Momentum falling',
  'Momentum alignment',
  'Momentum disagreement',
])
  register('Momentum', key, 'state', { derived: true });
for (const key of [
  'Bullish zero crossover',
  'Bearish zero crossover',
  'Negative to positive',
  'Positive to negative',
  'Positive falling to rising',
  'Negative falling to rising',
  'Momentum reversal',
  'Bullish divergence',
  'Bearish divergence',
])
  register('Momentum', key, 'event', { derived: true });
for (const key of ['Momentum', 'Previous momentum', 'Momentum slope', 'Momentum acceleration', 'Momentum duration'])
  register('Momentum', key, 'number', { derived: key !== 'Momentum' });
register('Momentum', 'Momentum change', 'number', { derived: true, value: (s) => s.values.get('Momentum slope') });
register('Momentum', 'Momentum deceleration', 'number', {
  derived: true,
  value: (s) => -(s.values.get('Momentum acceleration') ?? NaN),
});
register('Momentum', 'Normalized momentum', 'number', {
  derived: true,
  value: (s) => (s.price ? (100 * (s.values.get('Momentum') ?? NaN)) / s.price : NaN),
});
register('Momentum', 'Relative strength', 'number', {
  derived: true,
  description: 'Derived · absolute momentum as a percentage of its lookback maximum',
  value: (s, r) => {
    const x = s.momentum.slice(-r.lookback).map((p) => Math.abs(p.momentum ?? NaN)),
      max = Math.max(...x);
    return x.length === r.lookback && max ? (100 * x.at(-1)!) / max : NaN;
  },
});
register('Squeeze', 'Squeeze duration', 'number', { derived: true });
for (const name of [
  'Squeeze activation',
  'Squeeze release',
  'Bullish release',
  'Bearish release',
  'Rising release',
  'Falling release',
])
  register('Squeeze', name, 'event', { derived: true });
for (const name of ['SuperTrend buy', 'SuperTrend sell']) register('SuperTrend', name, 'event');
for (const name of ['SuperTrend bullish', 'SuperTrend bearish']) register('SuperTrend', name, 'state');
register('SuperTrend', 'SuperTrend band', 'number');
