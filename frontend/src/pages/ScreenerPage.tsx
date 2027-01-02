import { DateField } from '../components/common/DateField';
import { AnchoredPopover } from '../components/common/AnchoredPopover';
import { useState, useMemo, useRef } from 'react';
import {
  Bell,
  Bookmark,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  History,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ScanSearch,
  Settings2,
  Star,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { Dialog } from '../components/common/Dialog';
import { useApi } from '../hooks/useApi';
import { useWatchlist } from '../hooks/useWatchlist';
import { useResearchIndicators } from '../hooks/useResearchIndicators';
import { useInstrumentSearch } from '../hooks/useInstrumentSearch';
import { instrumentService } from '../services/instrumentService';
import { apiRequest } from '../services/api';
import { compactTimeframe as tf } from '../utils/timeframes';
import { Builder, Num, Select, SettingsPanel } from '../screener/Builder';
import { Results, download } from '../screener/Results';
import { examples, frames, id, modes, query, rule, rules, validate, type Query } from '../screener/query';
import { registry } from '../screener/registry';
import { settings } from '../screener/snapshot';
import { catalogue, checkPreset, path, recent, type Preset } from '../screener/presets';
import { Coverage } from '../screener/Coverage';
import type { Instrument } from '../types/api';
import { useScan } from '../screener/useScan';
import '../styles/screener.css';

const initial = () => query(rule('Bullish FVG'));
const label = (q: Query) =>
  rules(q.root)
    .map((r) => registry.get(r.feature)!.name + ' · ' + tf(r.frame))
    .join(', ');
export default function ScreenerPage() {
  const watch = useWatchlist(),
    list = useApi(catalogue, []),
    research = useResearchIndicators();
  const library = useApi(async (signal) => (await apiRequest<Preset[]>(path, { signal })).map(checkPreset), []);
  const builtins = useMemo(examples, []);
  const [draft, set] = useState(initial),
    [panel, show] = useState(''),
    [search, find] = useState(''),
    [expanded, expand] = useState(true);
  const [historical, history] = useState(false),
    [date, when] = useState(''),
    [error, fail] = useState('');
  const [selected, select] = useState<Preset>(),
    [name, rename] = useState(''),
    [alert, notify] = useState(false),
    [cooldown, delay] = useState(30);
  const [saving, save] = useState(false);
  const scan = useScan(),
    file = useRef<HTMLInputElement>(null),
    searchInput = useRef<HTMLInputElement>(null),
    discovery = useInstrumentSearch(search, !!search);
  const q = useMemo(
    () => (draft.linked ? { ...draft, config: settings(research.values) } : draft),
    [draft, research.values]
  );
  const source = list.data ?? [],
    saved = library.data ?? [];
  const watchIds = watch.data?.items.map((x) => x.instrument_id) ?? [];
  const options = [
    'Watchlist',
    'Custom',
    'Catalogue',
    ...new Set(source.map((x) => 'Market ' + x.market)),
    ...new Set(source.map((x) => 'Exchange ' + x.exchange)),
  ];
  const items = source.filter(
    (i) =>
      q.universe === 'Catalogue' ||
      (q.universe === 'Watchlist' && watchIds.includes(i.instrument_id)) ||
      (q.universe === 'Custom' && q.custom.includes(i.instrument_id)) ||
      q.universe === 'Market ' + i.market ||
      q.universe === 'Exchange ' + i.exchange
  );
  const selectedIds = q.universe === 'Custom' ? q.custom : q.universe === 'Watchlist' ? watchIds : [];
  const found = new Set(items.map(i => i.instrument_id));
  for (const id of new Set(selectedIds)) {
    if (!id || found.has(id)) continue;
    const [market, exchange, symbol] = id.split(':');
    items.push({ market, exchange, symbol, instrument_id: id, name: 'Missing catalogue listing', status: 'missing',
      currency: '', provider: '', provider_symbol: '', asset_type: market === 'crypto' ? 'crypto' : 'equity', supported_intervals: [] } as Instrument);
  }
  const available = new Set((items.length ? items : source).flatMap((i) => i.supported_intervals ?? []));
  const periods = frames.filter((x) => !available.size || available.has(x));
  const cutoff = historical ? Date.parse(date + 'Z') : undefined;
  const active = rules(q.root),
    rows = scan.rows;
  const blocked =
    list.loading ||
    !!list.error ||
    (q.linked && research.status.phase !== 'ready') ||
    (q.universe === 'Watchlist' && watch.loading);
  const alerts =
    selected?.alert &&
    JSON.stringify({ ...selected.query, config: selected.query.linked ? q.config : selected.query.config }) ===
      JSON.stringify(q)
      ? selected
      : undefined;
  const problem = error || scan.error || list.error || library.error || (q.universe === 'Watchlist' && watch.error);
  function update(next: Query) {
    scan.clear();
    if (next.universe !== q.universe || next.custom !== q.custom) {
      if (scan.interval === 'close') scan.pace('60');
    }
    fail('');
    set(next);
  }
  function load(next: Query, p?: Preset) {
    update(next);
    if (next.developing) history(false);
    select(p);
    rename(p?.name ?? '');
    notify(!!p?.alert);
    delay(p?.cooldown ?? 30);
    show('');
  }
  function run(live = false, refresh = false) {
    fail('');
    scan.start(q, items, cutoff, alerts, live, refresh);
  }
  function report(e: unknown) {
    fail(e instanceof Error ? e.message : 'Unable to complete request');
  }
  async function store(p: Preset) {
    save(true);
    try {
      checkPreset(p);
      const value = await apiRequest<Preset>(path, { method: 'POST', body: p });
      library.reload();
      load(value.query, value);
    } catch (e) {
      report(e);
    } finally {
      save(false);
    }
  }
  async function remove(p: Preset) {
    if (!confirm('Delete “' + p.name + '” from this workstation?')) return;
    try {
      await apiRequest(path + '/' + p.id, { method: 'DELETE' });
      library.reload();
      if (selected?.id === p.id) load(q);
    } catch (e) {
      report(e);
    }
  }
  function preset(): Preset {
    return {
      version: 1,
      id: selected?.id ?? id(),
      name: name.trim(),
      favorite: selected?.favorite ?? false,
      query: q,
      alert,
      cooldown,
    };
  }
  async function add(key: string) {
    try {
      if (!source.some((x) => x.instrument_id === key)) {
        const x = await instrumentService.get(key);
        if (!x.capabilities?.historical_ohlcv) throw Error('No candle history available');
        list.reload();
      }
      update({ ...q, universe: 'Custom', custom: [...new Set([...q.custom, key])] });
      find('');
    } catch (e) {
      report(e);
    }
  }
  const matching = source
    .filter((i) => (i.symbol + ' ' + i.name + ' ' + i.exchange).toLowerCase().includes(search.toLowerCase()))
    .slice(0, 25);
  const candidates = [
    ...new Map([...matching, ...(discovery.result?.items ?? [])].map((i) => [i.instrument_id, i])).values(),
  ];
  return (
    <section className="sc sc-page" aria-label="Smart Screener">
      <header className="sc-line sc-head">
        <h1>Smart Screener</h1>
        <button onClick={() => show('Presets')}>
          <Bookmark />
          {selected?.name ?? 'Presets'}
          <ChevronDown />
        </button>
        <button onClick={() => show('Save screen')}>Save</button>
        <button onClick={() => show('Save screen')} title="Configure alerts">
          <Bell />
          {alerts ? 'Alert saved' : 'Alerts'}
        </button>
        <button onClick={() => show('Indicator settings')}>
          <Settings2 />
          Indicators
        </button>
        <button
          className="sc-right"
          title="Reset configuration"
          onClick={() => {
            load(initial());
            history(false);
            find('');
          }}
        >
          <RotateCcw />
          Reset
        </button>
      </header>
      <div className="sc-line sc-universe">
        <label>Universe</label>
        <Select
          label="Universe"
          value={q.universe}
          options={options}
          format={(v) => (v === 'Catalogue' ? 'All catalogue listings' : v)}
          change={(universe) => update({ ...q, universe })}
        />
        <span className="sc-count">
          {list.loading ? 'Loading…' : items.length + (items.length === 1 ? ' listing' : ' listings')}
        </span>
        <div className="sc-search">
          <input
            ref={searchInput}
            type="search"
            role="combobox"
            aria-label="Instrument search"
            aria-autocomplete="list"
            aria-haspopup="listbox"
            aria-expanded={!!search}
            aria-controls={search ? 'sc-instrument-options' : undefined}
            placeholder="Add symbol or company"
            value={search}
            onChange={(e) => find(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') find('');
              else if (e.key === 'ArrowDown' && candidates.length) {
                e.preventDefault();
                document.querySelector<HTMLButtonElement>('#sc-instrument-options button')?.focus();
              } else if (e.key === 'Enter' && candidates.length) void add(candidates[0].instrument_id);
            }}
          />
          <AnchoredPopover open={!!search} anchorRef={searchInput} className="sc-options"
            id="sc-instrument-options" role="listbox" aria-label="Instrument search results"
            onDismiss={() => find('')} minWidth={Math.min(Math.max(searchInput.current?.offsetWidth ?? 0, 220), 330)}
            maxWidth={360} maxHeight={320}>
            {candidates.map((i, index) => (
              <button key={i.instrument_id} role="option" aria-selected={false}
                onKeyDown={(e) => {
                  const rows = Array.from(document.querySelectorAll<HTMLButtonElement>('#sc-instrument-options button'));
                  const next = e.key === 'ArrowDown' ? index + 1 : e.key === 'ArrowUp' ? index - 1 : -1;
                  if (e.key === 'Escape') { e.preventDefault(); find(''); searchInput.current?.focus(); }
                  else if (next >= 0 && rows[next]) { e.preventDefault(); rows[next].focus(); }
                  else if (e.key === 'ArrowUp' && index === 0) { e.preventDefault(); searchInput.current?.focus(); }
                  else if (e.key === 'Home') { e.preventDefault(); rows[0]?.focus(); }
                  else if (e.key === 'End') { e.preventDefault(); rows.at(-1)?.focus(); }
                }}
                onClick={() => void add(i.instrument_id)}>
                {i.symbol} · {i.exchange}
                <small>{i.name}</small>
              </button>
            ))}
            {!candidates.length && (
              <p role="status">{discovery.loading ? 'Searching…' : discovery.error || 'No supported listings'}</p>
            )}
          </AnchoredPopover>
        </div>
        <label>Default</label>
        <Select
          label="Default timeframe"
          value={q.frame}
          options={periods}
          format={tf}
          change={(frame) => update({ ...q, frame })}
        />
        <Select
          label="Candle mode"
          options={['Confirmed', 'Developing', 'Historical']}
          value={historical ? 'Historical' : q.developing ? 'Developing' : 'Confirmed'}
          change={(mode) => {
            history(mode === 'Historical');
            update({ ...q, developing: mode === 'Developing' });
          }}
        />
        {historical && (
          <>
            <DateField withTime label="As of UTC" value={date} onChange={value => {
              scan.clear();
              when(value);
            }} />
            UTC
          </>
        )}
      </div>
      {q.universe === 'Custom' && (
        <div className="sc-line sc-chips">
          {q.custom.map((key) => (
            <button key={key} onClick={() => update({ ...q, custom: q.custom.filter((x) => x !== key) })}>
              {key.split(':').slice(1).reverse().join(' · ')}
              <X />
            </button>
          ))}
        </div>
      )}
      {!items.length && !list.loading && <p>Search to create a custom list, or choose another universe.</p>}
      {historical && (
        <p>Historical scan · Completed bars only. Current catalogue membership can introduce survivorship bias.</p>
      )}
      {!q.linked && <p className="sc-warn">Using custom screener settings.</p>}
      {!historical && !q.developing && <small>Confirmed candles only · Live SuperView also includes the forming candle.</small>}
      {q.developing && (
        <p className="sc-warn">Developing · Current bars are provisional and may change or disappear.</p>
      )}
      <div className="sc-line sc-mode">
        <button onClick={() => expand(!expanded)} aria-expanded={expanded}>
          {expanded ? <ChevronUp /> : <ChevronDown />}Conditions · {active.length}
        </button>
        <Select
          label="Matching mode"
          options={modes}
          value={q.mode}
          change={(mode) => update({ ...q, mode, threshold: mode === 'Partial count' ? 1 : 70 })}
        />
        {q.mode !== 'Strict' && (
          <>
            Minimum{' '}
            <Num label="Threshold" min={0} value={q.threshold} change={(threshold) => update({ ...q, threshold })} />
            {q.mode === 'Partial count' ? 'matches' : '%'}
          </>
        )}
        <small>
          {q.mode === 'Strict'
            ? 'Evaluate group logic exactly'
            : 'Each enabled leaf counts once, with NOT applied. Required conditions must pass. Unknowns are excluded.'}
        </small>
      </div>
      {expanded && <Builder node={q.root} change={(root) => update({ ...q, root })} q={q} frames={periods} />}
      <div className="sc-line sc-command">
        {scan.running ? (
          <button onClick={scan.cancel}>
            <X />
            Cancel scan
          </button>
        ) : (
          <button className="sc-primary" disabled={blocked || !active.length} onClick={() => run()}>
            <ScanSearch />
            Scan
          </button>
        )}
        <button disabled={blocked || scan.running || !active.length} onClick={() => run(false, true)}>
          <RefreshCw />
          Refresh
        </button>
        {!historical && (
          <>
            <Select
              label="Refresh interval"
              disabled={scan.live}
              options={[
                '15',
                '30',
                '60',
                '300',
                '900',
                ...(items.length && items.every((x) => x.market === 'crypto') ? ['close'] : []),
              ]}
              value={scan.interval}
              format={(x) => (x === 'close' ? 'Candle close' : Number(x) < 60 ? x + ' sec' : Number(x) / 60 + ' min')}
              change={scan.pace}
            />
            <button
              disabled={blocked || (!scan.live && scan.running) || !active.length}
              onClick={() => (scan.live ? scan.cancel() : run(true, true))}
            >
              {scan.live ? (
                <>
                  <Pause />
                  Pause live
                </>
              ) : (
                <>
                  <Play />
                  Start live
                </>
              )}
            </button>
          </>
        )}
        <button onClick={() => show('Match history')}>
          <History />
          History · {scan.log.length}
        </button>
        <small className="sc-right">{scan.summary || (scan.running ? 'Scanning…' : 'Ready')}</small>
      </div>
      {problem && (
        <p role="alert" className="sc-down">
          {problem}
        </p>
      )}
      {q.linked && research.status.phase !== 'ready' && (
        <p>
          {research.status.phase === 'loading' ? (
            'Loading indicator settings…'
          ) : (
            <>
              SuperView settings unavailable. <button onClick={research.retry}>Retry</button>
            </>
          )}
        </p>
      )}
      {scan.requested > 0 && (
        <>
          <progress aria-label="Scan progress" value={scan.progress} max={scan.requested} />
          <Coverage rows={rows} q={q} requested={scan.requested} running={scan.running} elapsed={scan.elapsed}
            retry={id => scan.retry(q, items, cutoff, id)} />
        </>
      )}
      <Results rows={rows} q={q} cutoff={cutoff} fresh={scan.fresh} started={!!scan.requested} />
      <footer>
        Confluence measures condition matches only. Structural candidates have no validated strength. Live scans and
        alerts require this page and the local backend to stay open.
      </footer>
      {panel && (
        <Dialog
          title={panel}
          onClose={() => {
            show('');
            fail('');
          }}
        >
          <div className="sc sc-modal">
            {panel === 'Indicator settings' && <SettingsPanel q={q} frames={periods} update={update} />}
            {panel === 'Match history' && (
              <>
                {scan.log.map((msg, i) => (
                  <pre key={i}>{msg}</pre>
                ))}
                {!scan.log.length && <p>No transitions since the first scan of this query.</p>}
              </>
            )}
            {panel === 'Save screen' && (
              <>
                <label>
                  Preset name
                  <input value={name} maxLength={80} onChange={(e) => rename(e.target.value)} />
                </label>
                <label>
                  <input type="checkbox" checked={alert} onChange={() => notify(!alert)} />
                  Alert on new matches during live scans
                </label>
                {alert && (
                  <label>
                    Cooldown in minutes <Num label="Cooldown" min={0} max={10080} value={cooldown} change={delay} />
                  </label>
                )}
                <p>
                  Start live on this saved query. The first scan sets a baseline. Transitions appear in History and,
                  when permitted, browser notifications.
                </p>
                <div className="sc-line">
                  <button className="sc-primary" disabled={saving || !name.trim()} onClick={() => void store(preset())}>
                    {selected ? 'Update preset' : 'Create preset'}
                  </button>
                  {selected && (
                    <button
                      disabled={saving || !name.trim()}
                      onClick={() => void store({ ...preset(), id: id(), alert: false })}
                    >
                      <Copy />
                      Save a copy
                    </button>
                  )}
                </div>
              </>
            )}
            {panel === 'Presets' && (
              <>
                <div className="sc-line">
                  <input
                    hidden
                    ref={file}
                    type="file"
                    accept=".json"
                    onChange={async (e) => {
                      const f = e.target.files?.[0];
                      e.target.value = '';
                      if (!f) return;
                      try {
                        if (f.size > 250000) throw Error('File too large');
                        const p = checkPreset(JSON.parse(await f.text()));
                        await store({ ...p, id: id(), alert: false });
                      } catch {
                        fail('Invalid preset. Import a valid version 1 JSON file under 250 KB.');
                      }
                    }}
                  />
                  <button onClick={() => file.current?.click()}>
                    <Upload />
                    Import JSON
                  </button>
                  <button
                    onClick={() => {
                      try {
                        validate(q);
                        download('screen.json', JSON.stringify({ ...preset(), name: name || 'Screen' }, null, 2));
                      } catch (e) {
                        report(e);
                      }
                    }}
                  >
                    <Download />
                    Export current
                  </button>
                </div>
                {saved
                  .slice()
                  .sort((a, b) => Number(b.favorite) - Number(a.favorite))
                  .map((p) => (
                    <div key={p.id} className="sc-line">
                      <button onClick={() => load(p.query, p)}>
                        {p.name}
                        {p.alert && <Bell />}
                      </button>
                      <button
                        aria-label="Favorite" title="Favorite"
                        aria-pressed={p.favorite}
                        onClick={() => void store({ ...p, favorite: !p.favorite })}
                      >
                        <Star />
                      </button>
                      <button
                        aria-label="Duplicate preset" title="Duplicate preset"
                        onClick={() =>
                          void store({ ...p, id: id(), name: p.name.slice(0, 74) + ' copy', alert: false })
                        }
                      >
                        <Copy />
                      </button>
                      <button aria-label="Delete preset" title="Delete preset" onClick={() => void remove(p)}>
                        <Trash2 />
                      </button>
                    </div>
                  ))}
                <h3>Research examples</h3>
                <p>Unvalidated examples · Uses the selected universe</p>
                {Object.entries(builtins).map(([n, x]) => (
                  <button
                    key={n}
                    onClick={() => {
                      load({ ...x, universe: q.universe, custom: q.custom });
                      rename(n);
                    }}
                  >
                    {n}
                  </button>
                ))}
                <h3>Recent scans</h3>
                {recent().map((x, i) => (
                  <button key={i} onClick={() => load(x)}>
                    {label(x)}
                  </button>
                ))}
              </>
            )}
            {error && (
              <p className="sc-down" role="alert">
                {error}
              </p>
            )}
            <button
              onClick={() => {
                show('');
                fail('');
              }}
            >
              Close
            </button>
          </div>
        </Dialog>
      )}
    </section>
  );
}
