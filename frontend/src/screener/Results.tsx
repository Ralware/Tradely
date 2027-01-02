import { useMemo, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowDown,
  ArrowUp,
  Columns3,
  Download,
  ChartCandlestick,
  ChevronRight,
  Check,
  CircleHelp,
  X,
} from 'lucide-react';
import { Dialog } from '../components/common/Dialog';
import { instrumentPath } from '../utils/navigation';
import { compactTimeframe as tf } from '../utils/timeframes';
import { rules, type Query } from './query';
import { fmt, registry, type Rule } from './registry';
import type { Detail, Row } from './scan';
import { status as evaluation } from './diagnostics';
import { Select } from './Builder';

export function download(name: string, text: string, type = 'application/json') {
  const a = document.createElement('a');
  a.download = name;
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
const title = (r: Rule) => registry.get(r.feature)!.name + ' · ' + tf(r.frame);
const stamp = (seconds?: number | null) =>
  seconds ? new Date(seconds * 1000).toISOString().slice(0, 19).replace('T', ' ') + ' UTC' : 'Pending';
function status(ok: boolean | null) {
  return ok === true ? (
    <Check aria-label="Matched" className="sc-up" />
  ) : ok === false ? (
    <X aria-label="Failed" className="sc-down" />
  ) : (
    <CircleHelp aria-label="Unavailable" />
  );
}
function Mini({ d }: { d: Detail }) {
  const low = Math.min(...d.bars.map((b) => b.low)),
    high = Math.max(...d.bars.map((b) => b.high));
  const y = (n: number) => 8 + (126 * (high - n)) / (high - low || 1);
  const m = Math.max(...d.momentum.map((v) => Math.abs(v ?? 0))) || 1;
  return (
    <svg viewBox="0 0 420 212" role="img" aria-label="Candles and momentum histogram" className="sc-mini">
      <line x1={0} x2={420} y1={178} y2={178} stroke="var(--control-border)" />
      {d.bars.map((b, i) => {
        const x = 4 + 7 * i,
          v = d.momentum[i],
          h = (28 * Math.abs(v ?? 0)) / m;
        return (
          <g key={b.time} color={b.close >= b.open ? 'var(--up)' : 'var(--down)'}>
            <title>
              {stamp(b.time) + ' · ' + fmt(b.close) + ' · Momentum ' + (v === null ? 'warming up' : fmt(v))}
            </title>
            <path d={'M' + x + ' ' + y(b.high) + 'V' + y(b.low)} stroke="currentColor" />
            <rect
              x={x - 2.4}
              width={4.8}
              y={y(Math.max(b.open, b.close))}
              height={Math.max(1, Math.abs(y(b.open) - y(b.close)))}
              fill="currentColor"
            />
            {v != null && (
              <rect
                x={x - 2.5}
                width={5}
                y={v >= 0 ? 178 - h : 178}
                height={h}
                fill={v >= 0 ? 'var(--up)' : 'var(--down)'}
              />
            )}
          </g>
        );
      })}
    </svg>
  );
}
function Details({ row, q, cutoff, close }: { row: Row; q: Query; cutoff?: number; close: () => void }) {
  const [frame, set] = useState(row.data[0]?.frame);
  const d = row.data.find((x) => x.frame === frame);
  const link = (interval: string, time?: number) => {
    const series = row.data.find((x) => x.frame === interval)!;
    const screen = {
      config: row.config, interval, instrumentId: row.item.instrument_id, time,
      cutoff: series.status === 'final' ? series.evaluatedAt : undefined,
      identity: series.identity, days: series.days,
      firstTime: series.firstTime, lastTime: series.bars.at(-1)!.time, count: series.count,
    };
    return (
      <Link to={instrumentPath(row.item, { workspace: '/superview', interval })} state={{ screen }}>
        <ChartCandlestick />
        Open in SuperView · {tf(interval)}
      </Link>
    );
  };
  return (
    <Dialog title={row.item.symbol + ' · ' + row.item.exchange} onClose={close}>
      <div className="sc sc-detail">
        <p>
          {row.item.name} · {row.item.currency} ·{' '}
          {cutoff ? 'Historical ' + stamp(cutoff / 1000) : q.developing ? 'Developing' : 'Confirmed'}
        </p>
        <p>{d?.status === 'forming' ? 'SuperView opens live. Provisional readings can change.'
          : 'SuperView opens a paused replay at the scan cutoff.'} Drawing limits can hide active zones.</p>
        <b>{row.eligible ? row.score.toFixed(1) + '% confluence' : 'Confluence unavailable'}</b> · {row.matched} matched · {row.failed} failed · {row.unavailable}{' '}
        unavailable · {row.eligible} eligible
        {row.issues.map((x) => (
          <p key={x}>{x}</p>
        ))}
        {d && (
          <>
            <div className="sc-line">
              <Select
                label="Detail timeframe"
                options={row.data.map((x) => x.frame)}
                value={frame}
                change={set}
                format={tf}
              />
              <strong>{fmt(d.price)}</strong>
              {d.change != null && <span className={d.change >= 0 ? 'sc-up' : 'sc-down'}>{d.change.toFixed(2)}%</span>}
              {link(frame)}
            </div>
            <small>
              Evaluated {stamp(d.evaluatedAt / 1000)} · Candle {stamp(Date.parse(d.time) / 1000)} · {d.freshness} ·{' '}
              {d.status === 'forming' ? 'Provisional' : 'Confirmed'} · FVG source {tf(d.source)}
            </small>
            <Mini d={d} />
          </>
        )}
        <h3>Conditions</h3>
        {rules(q.root).map((r) => {
          const c = row.cells[r.id],
            z = c.zone;
          return (
            <section key={r.id}>
              <b>
                {status(row.effective[r.id])} {title(r)}
              </b>
              <p>{c.text} · {registry.get(r.feature)!.source}</p>
              {c.reading && (
                <p>
                  Reading ID <code>{c.reading.id}</code><br />
                  Candle {stamp(c.reading.time)} · Confirmation {stamp(c.reading.confirmationTime)} · Price {c.reading.price}
                </p>
              )}
              {c.ok !== row.effective[r.id] && <p>Negated by group</p>}
              {z && (
                <p>
                  Event ID <code>{z.id}</code><br />
                  {z.low}{z.high !== z.low ? ' – ' + z.high : ''}
                  {/FVG$| OB$/.test(z.type) && (z.invalid == null ? ' · Active' : ' · Invalidated')}
                  {z.confirmationTime == null && ' · Provisional'} · Origin {stamp(z.originTime)} ({c.originAge} bars ago)
                  <br />
                  Event candle {stamp(z.formationTime)} · Confirmation {stamp(z.confirmationTime)} · Available{' '}
                  {stamp(z.availableAt)}
                  {c.distance != null && <> · {fmt(c.distance)}% away</>}
                  {c.firstTouch && (
                    <>
                      {' '}
                      · First touch {stamp(c.firstTouch)} · Last {stamp(c.lastTouch)}
                    </>
                  )}
                  {c.invalidatedAt && <><br />Invalidation candle {stamp(c.invalidatedAt)} · Confirmation{' '}
                    {stamp(c.invalidationConfirmedAt)}</>}
                </p>
              )}
              {row.data.some((x) => x.frame === r.frame) && link(r.frame,
                z && /^(HH|HL|LH|LL|EQH|EQL|.* High|.* Low|P[DMW][HL]|.* FVG|.* OB)$/.test(z.type)
                  ? z.originTime : z?.formationTime ?? c.reading?.time)}
            </section>
          );
        })}
        {d && (
          <>
            <h3>Structural candidates · {tf(frame)}</h3>
            <p>
              Support · {d.levels[0]}
              <br />
              Resistance · {d.levels[1]}
            </p>
            <h3>Nearest active zones</h3>
            {!d.zones.length && <p>None detected</p>}
            {d.zones.map((z) => (
              <p key={z.id}>
                {z.type} · {fmt(z.low)} – {fmt(z.high)} · {fmt(z.penetration)}% filled · {z.tests}{' '}
                {z.tests === 1 ? 'retest' : 'retests'}
              </p>
            ))}
            <h3>Latest structure</h3>
            {!d.structure.length && <p>None detected</p>}
            {d.structure.map((z) => (
              <p key={z.id}>
                {z.type} · {stamp(z.confirmationTime)}
              </p>
            ))}
            <h3>Event history</h3>
            {d.events.map((z, i) => (
              <p key={i}>
                {z.type} · {stamp(z.confirmationTime)} · {fmt(z.low)}
              </p>
            ))}
          </>
        )}
        <details>
          <summary>Effective settings · {q.linked ? 'Saved SuperView' : 'Custom screener'}</summary>
          <pre>{JSON.stringify(row.config, null, 2)}</pre>
        </details>
        <button onClick={close}>Close</button>
      </div>
    </Dialog>
  );
}
interface Column {
  id: string;
  name: string;
  sort: (row: Row) => number | string | undefined | null;
  render: (row: Row) => ReactNode;
}
export function Results({
  rows,
  q,
  cutoff,
  fresh,
  started,
}: {
  rows: Row[];
  q: Query;
  cutoff?: number;
  fresh: Set<string>;
  started: boolean;
}) {
  const [search, filter] = useState(''),
    [mode, view] = useState('Matches'),
    [selected, open] = useState<Row>();
  const [sort, orderBy] = useState('score'),
    [asc, direction] = useState(false),
    [metric, measure] = useState('Value');
  const [width, size] = useState<Record<string, number>>({}),
    [hidden, hide] = useState<string[]>([]),
    [order, move] = useState<string[]>([]);
  const [columns, customize] = useState(false),
    [scroll, offset] = useState(0);
  const conditions = useMemo(() => rules(q.root), [q.root]);
  const defaultWidths = new Map(
    conditions.map((r) => [
      r.id,
      registry.get(r.feature)!.kind === 'zone' ? 475 : Math.max(230, title(r).length * 7 + 40),
    ])
  );
  const columnWidth = (key: string) => width[key] ?? defaultWidths.get(key) ?? (key === 'time' ? 185 : 145);
  const all = useMemo<Column[]>(() => [
    {
      id: 'price',
      name: 'Close',
      sort: (r) => r.data[0]?.price,
      render: (r) => (r.data.length ? fmt(r.data[0].price) + ' · ' + tf(r.data[0].frame) : 'Unavailable'),
    },
    {
      id: 'score',
      name: 'Confluence',
      sort: (r) => r.eligible ? r.score : undefined,
      render: (r) => r.eligible ? r.score.toFixed(1) + '% · ' + r.matched + '/' + r.eligible : 'Unavailable',
    },
    ...conditions.map(
      (r): Column => ({
        id: r.id,
        name: title(r),
        sort: (x) =>
          metric === 'Value'
            ? registry.get(r.feature)!.sortValue(x.cells[r.id])
            : x.cells[r.id][metric === 'Age' ? 'age' : 'distance'],
        render: (x) => (
          <>
            {status(x.effective[r.id])} {registry.get(r.feature)!.format(x.cells[r.id])}
          </>
        ),
      })
    ),
    {
      id: 'volume',
      name: 'Volume',
      sort: (r) => r.data[0]?.volume,
      render: (r) => (r.data[0]?.volume != null ? fmt(r.data[0].volume) : 'Unavailable'),
    },
    {
      id: 'time',
      name: 'Close / live open · UTC',
      sort: (r) => r.data[0]?.time,
      render: (r) => (r.data.length ? stamp(Date.parse(r.data[0].time) / 1000) : r.issues.join(' · ')),
    },
  ], [conditions, metric]);
  const ids = [...new Set([...order, ...all.map((c) => c.id)])].filter((k) => all.some((c) => c.id === k));
  const shown = ids.filter((k) => !hidden.includes(k)).map((k) => all.find((c) => c.id === k)!);
  const filtered = useMemo(
    () =>
      rows.filter(
        (r) =>
          (mode === 'Matches' ? r.pass : mode === 'Issues' ? r.unavailable || r.issues.length :
            mode === 'Errors' ? r.errors : mode === 'Unavailable conditions' ? r.unavailable :
            mode === 'Non-matches' ? evaluation(r) === 'evaluated' && !r.pass :
            mode === 'Partially evaluated' ? evaluation(r) === 'partial' : true) &&
          (r.item.symbol + ' ' + r.item.exchange + ' ' + r.item.name).toLowerCase().includes(search.toLowerCase())
      ),
    [mode, rows, search]
  );
  const list = useMemo(() => {
    const getter = all.find(c => c.id === sort)?.sort ?? ((r: Row) => r.item.symbol);
    return filtered.slice().sort((a, b) => {
      const x = getter(a),
        y = getter(b);
      return x == null
        ? y == null
          ? 0
          : 1
        : y == null
          ? -1
          : (asc ? 1 : -1) *
            (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y)));
    });
  }, [filtered, all, sort, asc]);
  const start = Math.min(Math.max(0, scroll - 5), Math.max(0, list.length - 24)),
    end = Math.min(start + 24, list.length);
  function exportCsv() {
    const quote = (x: string) => '"' + (/^[\s]*[=+@-]/.test(x) ? "'" : '') + x.replaceAll('"', '""') + '"';
    const lines = [
      [
        'Symbol',
        'Exchange',
        'Mode',
        'Cutoff',
        'Matched',
        'Eligible',
        'Score',
        'Close',
        'Frame',
        'Timestamp',
        'Volume',
        'Issues',
        ...conditions.map(title),
      ],
      ...list.map((r) => [
        r.item.symbol,
        r.item.exchange,
        cutoff ? 'Historical' : q.developing ? 'Developing' : 'Confirmed',
        cutoff ? new Date(cutoff).toISOString() : '',
        r.matched,
        r.eligible,
        r.eligible ? r.score : 'Unavailable',
        r.data[0]?.price,
        r.data[0]?.frame,
        r.data[0]?.time,
        r.data[0]?.volume,
        r.issues.join(' · '),
        ...conditions.map(
          (c) =>
            (r.effective[c.id] === null ? 'Unavailable' : r.effective[c.id] ? 'Matched' : 'Failed') +
            ' · ' +
            r.cells[c.id].text
        ),
      ]),
    ];
    download(
      'screener.csv',
      lines.map((line) => line.map((x) => quote(String(x ?? ''))).join(',')).join('\r\n'),
      'text/csv'
    );
  }
  const header = (key: string, name: string) => (
    <button
      onClick={() => {
        direction(key === sort ? !asc : true);
        orderBy(key);
      }}
    >
      {name}
      {key === sort && (asc ? <ArrowUp /> : <ArrowDown />)}
    </button>
  );
  return (
    <>
      <div className="sc-line sc-table-bar">
        <h2>
          Results <small>{list.length}</small>
        </h2>
        <Select label="Show results" options={['Matches', 'All instruments', 'Non-matches', 'Errors',
          'Unavailable conditions', 'Partially evaluated', 'Issues']} value={mode} change={view} />
        <input
          type="search"
          aria-label="Find in results"
          value={search}
          placeholder="Find in results"
          onChange={(e) => filter(e.target.value)}
        />
        <label className="sc-sort">Sort cells
          <Select label="Sort cells by" value={metric} options={['Value', 'Age', 'Distance']} change={measure} />
        </label>
        <button onClick={() => customize(true)}>
          <Columns3 />
          Columns
        </button>
        <button disabled={!list.length} onClick={exportCsv}>
          <Download />
          CSV
        </button>
      </div>
      <div className="sc-grid" onScroll={(e) => offset(Math.floor(e.currentTarget.scrollTop / 42))}>
        <table
          style={{
            width: 185 + shown.reduce((n, c) => n + columnWidth(c.id), 0),
          }}
        >
          <thead>
            <tr>
              <th>{header('symbol', 'Symbol')}</th>
              {shown.map((c) => (
                <th
                  key={c.id}
                  data-column={c.id}
                  style={{
                    maxWidth: 'none',
                    width: columnWidth(c.id),
                  }}
                >
                  {header(c.id, c.name)}
                  <span
                    className="sc-resize"
                    onPointerDown={(e) => {
                      const el = e.currentTarget;
                      el.setPointerCapture(e.pointerId);
                      const origin = e.clientX,
                        w = el.parentElement!.offsetWidth;
                      el.onpointermove = (ev) =>
                        size((old) => ({ ...old, [c.id]: Math.max(105, Math.min(800, w + ev.clientX - origin)) }));
                      el.onlostpointercapture = () => {
                        el.onpointermove = null;
                      };
                    }}
                  />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {start > 0 && <tr style={{ height: start * 42 }} />}
            {list.slice(start, end).map((r) => (
              <tr
                key={r.item.instrument_id}
                onClick={() => open(r)}
                className={fresh.has(r.item.instrument_id) ? 'sc-new' : ''}
              >
                <td>
                  <button onClick={() => open(r)}>
                    <ChevronRight />
                    {r.item.symbol} <small>{r.item.exchange}</small>
                  </button>
                </td>
                {shown.map((c) => (
                  <td key={c.id} data-column={c.id} title={r.cells[c.id]?.text ?? r.issues.join(' · ')}>
                    {c.render(r)}
                  </td>
                ))}
              </tr>
            ))}
            {end < list.length && <tr style={{ height: (list.length - end) * 42 }} />}
          </tbody>
        </table>
      </div>
      {!list.length && (
        <p className="sc-empty">
          {started
            ? 'No results in this view. Check Issues or adjust the filters.'
            : 'Select a universe and run a scan to see matching instruments.'}
        </p>
      )}
      {columns && (
        <Dialog title="Result columns" onClose={() => customize(false)}>
          <div className="sc">
            {ids.map((key, i) => (
              <div className="sc-line sc-setting" key={key}>
                <label>
                  <input
                    type="checkbox"
                    checked={!hidden.includes(key)}
                    onChange={(e) => hide(e.target.checked ? hidden.filter((k) => k !== key) : [...hidden, key])}
                  />
                  {all.find((c) => c.id === key)!.name}
                </label>
                <NumWidth value={columnWidth(key)} change={(w) => size({ ...width, [key]: w })} />
                <button
                  aria-label="Move column up" title="Move column up"
                  disabled={!i}
                  onClick={() => {
                    const a = ids.slice();
                    a.splice(i - 1, 2, key, ids[i - 1]);
                    move(a);
                  }}
                >
                  <ArrowUp />
                </button>
                <button
                  aria-label="Move column down" title="Move column down"
                  disabled={i === ids.length - 1}
                  onClick={() => {
                    const a = ids.slice();
                    a.splice(i, 2, ids[i + 1], key);
                    move(a);
                  }}
                >
                  <ArrowDown />
                </button>
              </div>
            ))}
            <button onClick={() => customize(false)}>Done</button>
          </div>
        </Dialog>
      )}
      {selected && (
        <Details
          row={rows.find((x) => x.item.instrument_id === selected.item.instrument_id) ?? selected}
          q={q}
          cutoff={cutoff}
          close={() => open(undefined)}
        />
      )}
    </>
  );
}
function NumWidth({ value, change }: { value: number; change: (v: number) => void }) {
  return (
    <input
      aria-label="Width"
      type="range"
      min={105}
      max={800}
      value={value}
      onChange={(e) => change(e.target.valueAsNumber)}
    />
  );
}
