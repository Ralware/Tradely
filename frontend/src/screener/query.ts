import {
  registry,
  comparisons,
  selections,
  units,
  numeric,
  needsA,
  rangeOp,
  type Rule,
  type Group,
  type Result,
} from './registry';
import { settings, type Config } from './snapshot';
import { timeframesFor } from '../utils/timeframes';

export const frames = timeframesFor('crypto').map((t) => t.id);
export const modes = ['Strict', 'Partial count', 'Partial %', 'Weighted'] as const;
export interface Query {
  version: 1;
  root: Group;
  frame: string;
  mode: (typeof modes)[number];
  threshold: number;
  config: Config;
  linked: boolean;
  developing: boolean;
  universe: string;
  custom: string[];
}
export type Node = Rule | Group;
export const id = () => crypto.randomUUID();
export function rule(feature: string, frame = '1d', op?: string, a?: number): Rule {
  const def = registry.get(feature)!;
  return {
    feature,
    frame,
    id: id(),
    enabled: true,
    op: op ?? def.ops[0],
    a: a ?? (def.kind === 'event' ? 5 : 1),
    b: 10,
    compare: def.kind === 'number' ? '≥' : '≤',
    weight: 1,
    required: false,
    lookback: 50,
    unit: '%',
    pick: 'Nearest',
  };
}
export function group(logic: Group['logic'] = 'AND', ...children: Node[]): Group {
  return { logic, id: id(), children, enabled: true };
}
export function query(...nodes: Node[]): Query {
  return {
    version: 1,
    root: group('AND', ...nodes),
    frame: '1d',
    mode: 'Strict',
    threshold: 70,
    config: settings(),
    linked: true,
    developing: false,
    universe: 'Watchlist',
    custom: [],
  };
}
export function rules(n: Node): Rule[] {
  return !n.enabled ? [] : 'children' in n ? n.children.flatMap(rules) : [n];
}
export function duplicate(n: Node): Node {
  return 'children' in n ? { ...n, id: id(), children: n.children.map(duplicate) } : { ...n, id: id() };
}
function assert(ok: unknown, message = 'Invalid screener query'): asserts ok {
  if (!ok) throw Error(message);
}
export function validate(q: Query, execute = true) {
  assert(
    q &&
      q.version === 1 &&
      q.root?.enabled === true &&
      Array.isArray(q.root.children) &&
      frames.includes(q.frame) &&
      modes.includes(q.mode)
  );
  assert(
    typeof q.linked === 'boolean' &&
      typeof q.developing === 'boolean' &&
      typeof q.universe === 'string' &&
      /^(Watchlist|Catalogue|Custom|Market [a-z]+|Exchange [A-Za-z0-9._ -]{1,50})$/.test(q.universe)
  );
  assert(
    Array.isArray(q.custom) &&
      q.custom.length <= 10000 &&
      q.custom.every((x) => typeof x === 'string' && /^[a-z]+:[A-Za-z0-9._-]+:[^\s:/\\]{1,60}$/.test(x))
  );
  assert(q.config?.superview_smc_v1 && q.config.superview_squeeze_v1);
  for (const [k, v] of Object.entries(settings(q.config)))
    for (const [field, value] of Object.entries(v))
      assert(q.config[k as keyof Config][field] === value, 'Check indicator settings');
  assert(
    Number.isFinite(q.threshold) &&
      q.threshold >= 0 &&
      (q.mode === 'Partial count' ? Number.isInteger(q.threshold) && q.threshold <= 512 : q.threshold <= 100),
    'Check match threshold'
  );
  const ids = new Set<string>();
  function check(n: Node, depth: number) {
    assert(depth <= 16 && ids.size < 512, 'Use at most 512 nodes and 16 nested groups');
    assert(
      n &&
        typeof n.id === 'string' &&
        /^[a-zA-Z0-9-]{1,64}$/.test(n.id) &&
        !ids.has(n.id) &&
        !['symbol', 'price', 'score', 'volume', 'time', 'constructor', 'toString'].includes(n.id) &&
        typeof n.enabled === 'boolean'
    );
    ids.add(n.id);
    if ('children' in n) {
      assert(Array.isArray(n.children) && ['AND', 'OR', 'NOT'].includes(n.logic));
      for (const child of n.children) check(child, depth + 1);
      return;
    }
    const f = registry.get(n.feature);
    assert(
      f &&
        frames.includes(n.frame) &&
        f.ops.includes(n.op) &&
        comparisons.includes(n.compare) &&
        units.includes(n.unit) &&
        selections.includes(n.pick)
    );
    assert(
      typeof n.required === 'boolean' && Number.isFinite(n.weight) && n.weight > 0 && n.weight <= 10000,
      'Weight must be positive and at most 10,000'
    );
    assert(
      [n.a, n.b].every((x) => Number.isFinite(x) && Math.abs(x) <= 1e15) &&
        Number.isInteger(n.lookback) &&
        n.lookback > 0 &&
        n.lookback <= 20000,
      'Check values and lookback'
    );
    if (needsA(n.op) && (!numeric(n.op) || /age|Retests|interaction/.test(n.op)))
      assert(
        [n.a, ...(rangeOp(n) ? [n.b] : [])].every((x) => Number.isInteger(x) && x >= 0 && x <= 20000),
        'Use whole candle counts from 0 to 20,000'
      );
    if (numeric(n.op) && n.op !== 'Value')
      assert(
        n.a >= 0 && (n.op !== 'Penetration %' || Math.max(n.a, rangeOp(n) ? n.b : 0) <= 100),
        'Check measurement range'
      );
    if (rangeOp(n)) assert(n.a <= n.b, 'Range minimum exceeds maximum');
  }
  check(q.root, 0);
  if (execute) assert(rules(q.root).length, 'Enable at least one condition');
  return q;
}
type Truth = boolean | null;
const negate = (x: Truth) => (x === null ? null : !x);
export function match(q: Query, cells: Record<string, Result>) {
  let matched = 0,
    failed = 0,
    unavailable = 0,
    total = 0,
    earned = 0,
    mandatory = true,
    optional = 0,
    hits = 0;
  const effective: Record<string, Truth> = {};
  function visit(n: Node, invert = false): Truth | undefined {
    if (!n.enabled) return;
    if ('children' in n) {
      const children = n.children.map((x) => visit(x, invert !== (n.logic === 'NOT'))).filter((x) => x !== undefined);
      if (!children.length) return;
      const any = n.logic === 'OR';
      const result = children.includes(any) ? any : children.includes(null) ? null : !any;
      return n.logic === 'NOT' ? negate(result) : result;
    }
    const raw = cells[n.id]?.ok ?? null,
      ok = invert ? negate(raw) : raw;
    effective[n.id] = ok;
    if (q.mode !== 'Strict' && n.required && ok !== true) mandatory = false;
    if (ok === null) unavailable++;
    else {
      const weight = q.mode === 'Weighted' ? n.weight : 1;
      if (ok) matched++;
      else failed++;
      if (!n.required) {
        optional++;
        if (ok) hits++;
      }
      if (!n.required || q.mode === 'Strict') {
        total += weight;
        if (ok) earned += weight;
      }
    }
    return raw;
  }
  const strict = visit(q.root);
  const score = total ? (100 * earned) / total : mandatory && matched ? 100 : 0;
  const eligible = matched + failed;
  const allRequired = rules(q.root).every((r) => r.required);
  const pass =
    mandatory &&
    (q.mode === 'Strict'
      ? strict === true
      : allRequired ||
        (optional > 0 &&
          (q.mode === 'Partial count' ? hits : q.mode === 'Partial %' ? (100 * hits) / optional : score) >=
            q.threshold));
  return { pass, score, matched, failed, unavailable, eligible, effective };
}

export function examples() {
  const items: Record<string, Query> = {};
  for (const side of ['Bullish', 'Bearish']) {
    const bull = side === 'Bullish',
      momentum = bull ? 'positiveRising' : 'negativeFalling',
      gap = 'Active ' + side + ' FVG';
    const structure = (frame: string) => rule('Swing ' + side + ' CHoCH', frame, 'Within', 3);
    items[side + ' SMC Confluence'] = query(
      rule('Swing ' + side.toLowerCase() + ' trend'),
      rule(gap, '4h', 'Distance', 1),
      rule(bull ? 'Support' : 'Resistance', '4h', 'Distance', 1),
      rule(momentum, '1h'),
      structure('15m')
    );
    items[side + ' FVG Retest'] = query(
      rule(gap, '1d', 'Distance', 1),
      rule(momentum),
      group('OR', structure('1d'), rule('Swing ' + side + ' BOS'))
    );
    const range = bull ? 'Discount' : 'Premium';
    items[range + ' Zone Reversal'] = query(
      rule(range),
      rule(bull ? 'EQL sweep' : 'EQH sweep'),
      structure('1d'),
      rule(bull ? 'Momentum rising' : 'Momentum falling')
    );
  }
  items['Squeeze Release'] = query(
    rule('Squeeze release'),
    group(
      'OR',
      ...['Bullish', 'Bearish'].map((side) =>
        group(
          'AND',
          rule(side === 'Bullish' ? 'Positive momentum' : 'Negative momentum'),
          group('OR', rule('Swing ' + side + ' BOS'), rule('Swing ' + side + ' CHoCH'))
        )
      )
    )
  );
  return items;
}
