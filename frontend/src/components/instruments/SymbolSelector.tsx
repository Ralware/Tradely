import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useInstrumentSearch } from '../../hooks/useInstrumentSearch';
import { useWatchlist } from '../../hooks/useWatchlist';
import { recentListings, type RecentListing } from "../../services/recentSymbols";
import { instrumentService } from '../../services/instrumentService';
import type { Instrument, Market } from '../../types/api';
import { instrumentIdFromLegacy } from '../../utils/navigation';
import { Dialog } from '../common/Dialog';
import { Icon } from '../common/Icon';
import { InstrumentOption } from './InstrumentOption';

const categories: { value: Market | 'all'; label: string }[] = [
  { value: 'all', label: 'All' }, { value: 'crypto', label: 'Crypto' },
  { value: 'india', label: 'India' }, { value: 'global', label: 'Global' },
];

export function SymbolSelector({ symbol, onSelect, label = 'Select symbol' }: {
  symbol?: string;
  onSelect: (instrument: Instrument) => void;
  label?: string;
}) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  function close() {
    setOpen(false);
    queueMicrotask(() => trigger.current?.focus({ preventScroll: true }));
  }
  return <>
    <button ref={trigger} type="button" className="workspace-symbol-trigger interaction-surface" aria-haspopup="dialog"
      aria-expanded={open} onClick={() => setOpen(true)}>
      {!symbol && <Icon name="search" size={14} />}
      <span>{symbol || label}</span>
    </button>
    {open && <SymbolDialog onClose={close} onSelect={instrument => {
      close();
      onSelect(instrument);
    }} />}
  </>;
}

function SymbolDialog({ onSelect, onClose }: { onSelect: (instrument: Instrument) => void; onClose: () => void }) {
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<Market | 'all'>('all');
  const [active, setActive] = useState(0);
  const [resolving, setResolving] = useState(false);
  const [error, setError] = useState<string>();
  const request = useRef<AbortController | null>(null);
  const listId = useId();
  const [recents] = useState(recentListings);
  const watchlist = useWatchlist();
  const search = useInstrumentSearch(query, true);
  const rows = useMemo(() => {
    const watched: RecentListing[] = (watchlist.data?.items ?? []).map(row => ({
      ...row,
      instrument_id: row.instrument_id ?? instrumentIdFromLegacy(row.symbol, row.market, row.exchange),
      name: row.name ?? row.symbol,
      exchange: row.exchange ?? '',
      currency: row.currency ?? undefined,
    }));
    const result = search.result;
    const groups = query.trim()
      ? [{ name: 'Results', rows: [...(result?.instrument ? [result.instrument] : []), ...(result?.candidates ?? [])] }]
      : [{ name: 'Watchlist', rows: watched }, { name: 'Recently viewed', rows: recents }];
    const seen = new Set<string>();
    return groups.flatMap(group => group.rows.filter(row => {
      if ((category !== 'all' && row.market !== category) || seen.has(row.instrument_id)) return false;
      seen.add(row.instrument_id);
      return true;
    }).map(row => ({ row, group: group.name })));
  }, [watchlist.data, recents, search.result, query, category]);
  const activeIndex = Math.min(active, rows.length - 1);
  const optionId = (index: number) => listId + '-' + index;

  useLayoutEffect(() => {
    if (activeIndex >= 0) document.getElementById(listId + '-' + activeIndex)?.scrollIntoView({ block: 'nearest' });
  }, [activeIndex, listId]);
  useEffect(() => () => request.current?.abort(), []);

  function abortSelection() {
    request.current?.abort();
    request.current = null;
    setResolving(false);
    setError(undefined);
    setActive(0);
  }

  async function choose(row: RecentListing) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setResolving(true);
    setError(undefined);
    try {
      const instrument = await instrumentService.get(row.instrument_id, controller.signal);
      if (!controller.signal.aborted) onSelect(instrument);
    } catch (caught) {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : 'Listing unavailable.');
    } finally {
      if (request.current === controller && !controller.signal.aborted) {
        request.current = null;
        setResolving(false);
      }
    }
  }

  const status = resolving ? 'Resolving symbol…' : search.loading ? 'Searching…' : search.result?.status === 'unsupported'
    ? search.result.message ?? 'Market data unavailable for this listing.'
    : !query.trim() && watchlist.loading && !rows.length ? 'Loading watchlist…'
    : !rows.length ? (query.trim() ? 'No matching listings.' : 'Search for a ticker or instrument name.') : null;

  return <Dialog title="Symbol search" className="symbol-dialog" onClose={onClose} initialFocus="[role=combobox]">
    <input className="symbol-query instrument-query" role="combobox" aria-label="Ticker or instrument name" autoComplete="off"
      aria-autocomplete="list" aria-controls={listId} aria-expanded={Boolean(rows.length)}
      aria-activedescendant={activeIndex < 0 ? undefined : optionId(activeIndex)} value={query}
      placeholder="Search ticker or name" onChange={event => { abortSelection(); setQuery(event.target.value); }}
      onKeyDown={event => {
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
          event.preventDefault();
          if (rows.length) setActive((activeIndex + (event.key === 'ArrowDown' ? 1 : -1) + rows.length) % rows.length);
        } else if (event.key === 'Enter' && rows[activeIndex]) {
          event.preventDefault();
          void choose(rows[activeIndex].row);
        }
      }} />
    <div className="symbol-categories" aria-label="Markets">
      {categories.map(item => <button key={item.value} type="button" className="interaction-surface" aria-pressed={item.value === category}
        onClick={() => { abortSelection(); setCategory(item.value); }}>{item.label}</button>)}
    </div>
    {(error || search.error || (!query.trim() && watchlist.error)) && <p role="alert">{error || search.error || watchlist.error}</p>}
    {status && <p className="symbol-status" role="status">{status}</p>}
    <div className="symbol-results" id={listId} role="listbox" aria-label="Listings" aria-busy={resolving || search.loading}>
      {rows.map(({ row, group }, index) => <div role="presentation" key={row.instrument_id}>
        {rows[index - 1]?.group !== group && <div className="symbol-group">{group}</div>}
        <InstrumentOption listing={row} id={optionId(index)} active={index === activeIndex}
          disabled={resolving} onMouseMove={() => setActive(index)} onClick={() => void choose(row)} />
      </div>)}
    </div>
  </Dialog>;
}

export function InstrumentHeader({ symbol, name, onSelect }: {
  symbol?: string; name?: string | null; onSelect: (instrument: Instrument) => void;
}) {
  const expansion = name?.trim();
  return <>
    <SymbolSelector symbol={symbol} onSelect={onSelect} />
    {expansion && expansion.toUpperCase() !== symbol?.trim().toUpperCase() &&
      <h1 className="instrument-expansion">{expansion}</h1>}
  </>;
}
