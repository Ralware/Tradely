import { ThemedSelect } from '../components/common/ThemedSelect';
import { useState, useRef } from 'react';
import { ArrowDown, ArrowUp, Copy, FolderPlus, Plus, Activity, Check, Clock3, Layers, MapPin, Trash2, ChevronDown, X } from 'lucide-react';
import { Dialog, DialogLayer } from '../components/common/Dialog';
import { compactTimeframe } from '../utils/timeframes';
import { researchFields, researchKinds } from '../indicators/researchSettings';
import { inputs } from './snapshot';
import { duplicate, group, rule, type Node, type Query } from './query';
import {
  registry,
  selections,
  units,
  comparisons,
  needsA,
  numeric,
  rangeOp,
  unitOp,
  type Rule,
  type Group,
} from './registry';

export function Select<T extends string>({
  value,
  options,
  label,
  change,
  format = (x) => x,
  disabled = false,
}: {
  value: T;
  options: readonly T[];
  label: string;
  change: (x: T) => void;
  format?: (x: T) => string;
  disabled?: boolean;
}) {
  return (
    <ThemedSelect
      value={value}
      aria-label={label}
      title={label}
      disabled={disabled}
      onChange={(e) => change(e.target.value as T)}
    >
      {!options.includes(value) && (
        <option disabled value={value}>
          {value} unavailable
        </option>
      )}
      {options.map((x) => (
        <option key={x} value={x}>
          {format(x)}
        </option>
      ))}
    </ThemedSelect>
  );
}
export function Num({
  value,
  label,
  change,
  min,
  max,
  step = 'any',
}: {
  value: number;
  label: string;
  change: (x: number) => void;
  min?: number;
  max?: number;
  step?: number | string;
}) {
  return (
    <input
      aria-label={label}
      title={label}
      type="number"
      min={min}
      max={max}
      step={step}
      value={Number.isFinite(value) ? value : ''}
      onChange={(e) => change(e.target.valueAsNumber)}
    />
  );
}
function Catalogue({ choose, close, current }: { choose: (key: string) => void; close: () => void; current?: string }) {
  const menu = useRef<HTMLDivElement>(null);
  const [filter, setFilter] = useState(''),
    [category, setCategory] = useState('All categories');
  const all = [...registry.values()];
  const matches = all.filter(
    (f) =>
      (category === 'All categories' || category === f.category) &&
      filter
        .trim()
        .toLowerCase()
        .split(/\s+/)
        .every((word) =>
          [
            f.name,
            f.key,
            f.description,
            ...f.ops,
            f.kind === 'zone'
              ? 'fill size nearest source age validity confluence overlap retest'
              : f.kind === 'level'
                ? 'nearest near distance price above below touch'
                : '',
            f.kind === 'event'
              ? 'detected recency age candles occurrence'
              : f.kind === 'state'
                ? 'state duration consecutive'
                : '',
          ]
            .join(' ')
            .toLowerCase()
            .includes(word)
        )
  );
  const groups = new Map<string, typeof matches>();
  for (const f of matches) {
    if (!groups.has(f.category)) groups.set(f.category, []);
    groups.get(f.category)!.push(f);
  }
  function navigate(event: React.KeyboardEvent) {
    if (event.target instanceof HTMLSelectElement || (event.target as HTMLElement).closest('[role=combobox]')) return;
    const rows = Array.from(menu.current?.querySelectorAll('button') ?? []);
    if (!rows.length) return;
    const index = rows.indexOf(event.target as HTMLButtonElement);
    if (event.key === 'Enter' && event.target instanceof HTMLInputElement) {
      event.preventDefault();
      rows[0].click();
      return;
    }
    const target = event.key === 'ArrowDown' ? (index + 1) % rows.length :
      event.key === 'ArrowUp' ? (index <= 0 ? rows.length - 1 : index - 1) :
      index >= 0 && event.key === 'Home' ? 0 : index >= 0 && event.key === 'End' ? rows.length - 1 : -1;
    if (target >= 0) {
      event.preventDefault();
      rows[target].focus();
    }
  }
  return (
    <Dialog title="Choose a condition" onClose={close} initialFocus="input">
      <div className="sc-catalog sc" onKeyDown={navigate}>
        <button className="sc-close" aria-label="Close condition selector" onClick={close}><X /></button>
        <div className="sc-line">
          <input type="search" aria-label="Search conditions" placeholder="Search features or operators"
            value={filter} onChange={(e) => setFilter(e.target.value)} />
          <Select label="Category" options={['All categories', ...new Set(all.map(f => f.category))]}
            value={category} change={setCategory} />
        </div>
        <div className="sc-menu" ref={menu}>
          {[...groups].map(([name, features]) => <section key={name} aria-label={name}>
            <h3>{name}</h3>
            {features.map(f => {
              const Icon = f.kind === 'zone' ? Layers : f.kind === 'level' ? MapPin : f.kind === 'event' ? Clock3 : Activity;
              return <button key={f.key} aria-current={current === f.key || undefined} onClick={() => choose(f.key)}>
                <Icon aria-hidden="true" />
                <span><b>{f.name}</b><small>{f.description}</small></span>
                {current === f.key && <Check aria-hidden="true" />}
              </button>;
            })}
          </section>)}
          {!matches.length && <p>No conditions found.</p>}
        </div>
        <footer>{matches.length} conditions · <ArrowUp aria-hidden="true" /><ArrowDown aria-hidden="true" /> Navigate · Enter Choose · Esc Close</footer>
      </div>
    </Dialog>
  );
}
type Props = { q: Query; frames: string[] };
function Condition({ r, set, q, frames }: { r: Rule; set: (r: Rule) => void } & Props) {
  const [open, show] = useState(false),
    def = registry.get(r.feature)!;
  const update = (changes: Partial<Rule>) => set({ ...r, ...changes });
  const op = r.op,
    params = def.parameters(r),
    look = params.includes('lookback');
  return (
    <>
      <button className="sc-feature" aria-haspopup="dialog" aria-expanded={open} data-tooltip={def.description} onClick={() => show(true)}>
        {def.name}
        <ChevronDown />
      </button>
      <DialogLayer active={open ? 'edit' : null}>{() => (
        <Catalogue current={r.feature}
          close={() => show(false)}
          choose={(feature) => {
            update({
              feature,
              op: registry.get(feature)!.ops[0],
              compare: registry.get(feature)!.kind === 'number' ? '≥' : '≤',
            });
            show(false);
          }}
        />
      )}</DialogLayer>
      <Select
        label="Condition timeframe"
        value={r.frame}
        options={frames}
        change={(frame) => update({ frame })}
        format={compactTimeframe}
      />
      {params.includes('pick') && (
        <Select label="Candidate" value={r.pick} options={selections} change={(pick) => update({ pick })} />
      )}
      {def.ops.length > 1 && (
        <Select
          label="Operator"
          format={(x) =>
            x === 'Penetration %' && r.feature.includes('FVG')
              ? 'Fill %'
              : x === 'Origin age' && r.feature.endsWith('OB')
                ? 'Source candle age'
                : x
          }
          options={def.ops}
          value={op}
          change={(op) => update({ op })}
        />
      )}
      {numeric(op) && (
        <Select label="Comparison" options={comparisons} value={r.compare} change={(compare) => update({ compare })} />
      )}
      {needsA(op) && <Num label="Value" value={r.a} change={(a) => update({ a })} />}
      {rangeOp(r) && <Num label="Maximum" value={r.b} change={(b) => update({ b })} />}
      {unitOp(op) && <Select label="Unit" value={r.unit} options={units} change={(unit) => update({ unit })} />}
      {look && (
        <>
          in <Num label="Lookback" value={r.lookback} change={(lookback) => update({ lookback })} />
        </>
      )}
      {(look || (!numeric(op) && needsA(op))) && <small>candles</small>}
      {q.mode !== 'Strict' && (
        <label>
          <input type="checkbox" checked={r.required} onChange={() => update({ required: !r.required })} />
          Required
        </label>
      )}
      {q.mode === 'Weighted' && !r.required && (
        <>
          Weight <Num label="Weight" value={r.weight} change={(weight) => update({ weight })} />
        </>
      )}
    </>
  );
}
export function Builder({ node, change, ...props }: { node: Group; change: (n: Group) => void } & Props) {
  const [adding, show] = useState(false);
  const children = node.children;
  function splice(index: number, count: number, ...items: Node[]) {
    const next = children.slice();
    next.splice(index, count, ...items);
    change({ ...node, children: next });
  }
  return (
    <section className="sc-group" aria-label="Condition group">
      <div className="sc-line sc-group-head">
        <Select
          label="Group logic"
          value={node.logic}
          options={['AND', 'OR', 'NOT'] as const}
          change={(logic) => change({ ...node, logic })}
        />
        <small>{{ AND: 'All conditions', OR: 'Any condition', NOT: 'Negate all together' }[node.logic]}</small>
        <button onClick={() => show(true)}>
          <Plus />
          Condition
        </button>
        <button onClick={() => splice(children.length, 0, group('OR'))}>
          <FolderPlus />
          Group
        </button>
      </div>
      <DialogLayer active={adding ? 'add' : null}>{() => (
        <Catalogue
          close={() => show(false)}
          choose={(feature) => {
            splice(children.length, 0, rule(feature, props.q.frame));
            show(false);
          }}
        />
      )}</DialogLayer>
      {children.map((n, i) => {
        const set = (next: Node) => splice(i, 1, next);
        const actions = (
          <div className="sc-line sc-tools">
            <button aria-label="Move up" title="Move up" disabled={!i} onClick={() => splice(i - 1, 2, n, children[i - 1])}>
              <ArrowUp />
            </button>
            <button
              aria-label="Move down" title="Move down"
              disabled={i === children.length - 1}
              onClick={() => splice(i, 2, children[i + 1], n)}
            >
              <ArrowDown />
            </button>
            <button aria-label="Duplicate" title="Duplicate" onClick={() => splice(i + 1, 0, duplicate(n))}>
              <Copy />
            </button>
            <button aria-label="Remove" title="Remove" onClick={() => splice(i, 1)}>
              <Trash2 />
            </button>
          </div>
        );
        return (
          <div key={n.id} className={'sc-line sc-rule' + (n.enabled ? '' : ' sc-disabled')}>
            <input
              aria-label="Enabled"
              type="checkbox"
              checked={n.enabled}
              onChange={() => set({ ...n, enabled: !n.enabled })}
            />
            {'children' in n ? <Builder {...props} node={n} change={set} /> : <Condition r={n} set={set} {...props} />}
            {actions}
          </div>
        );
      })}
      {!children.length && <p>Add a condition to this group. Empty groups are ignored.</p>}
    </section>
  );
}

export function SettingsPanel({ q, frames, update }: { update: (q: Query) => void } & Props) {
  return (
    <div className="sc">
      <label>
        <input type="checkbox" checked={q.linked} onChange={() => update({ ...q, linked: !q.linked })} />
        Follow saved SuperView settings
      </label>
      <p>Internal length 5 · ATR 200 · Completed daily, weekly and monthly levels where available.</p>
      {researchKinds.map((k) => (
        <fieldset key={k} disabled={q.linked}>
          <legend>{k === 'superview_smc_v1' ? 'SMC + SuperTrend' : 'Squeeze Momentum'}</legend>
          {researchFields[k]
            .filter((f) => inputs[k].includes(f.key))
            .map((f) => {
              const x = q.config[k][f.key];
              const set = (v: typeof x) =>
                update({ ...q, config: { ...q.config, [k]: { ...q.config[k], [f.key]: v } } });
              const label = f.key === 'timeframe' ? 'FVG source' : f.key === 'stFrame' ? 'SuperTrend source' : f.label;
              return (
                <label className="sc-line sc-setting" key={f.key}>
                  {label}
                  {typeof x === 'boolean' ? (
                    <input type="checkbox" checked={x} onChange={() => set(!x)} />
                  ) : typeof x === 'number' ? (
                    <Num label={label} value={x} min={f.min} max={f.max} step={f.step} change={set} />
                  ) : (
                    <Select
                      label={label}
                      value={x}
                      options={f.options!.filter(
                        (x) =>
                          !['timeframe', 'stFrame'].includes(f.key) || x === 'Chart timeframe' || frames.includes(x)
                      )}
                      change={set}
                    />
                  )}
                </label>
              );
            })}
        </fieldset>
      ))}
    </div>
  );
}
