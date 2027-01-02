import { ArrowUp, ArrowDown, Clock3, ChevronDown, Ellipsis, PanelRightClose, Plus, RefreshCw, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useSelectedInstrument } from '../../contexts/SelectedInstrumentContext';
import { pricePrecisionFor } from '../../utils/precision';
import type { WatchlistItem } from '../../types/api';
import { formatCompact, formatNumber, formatPercent, formatSignedFixed } from '../../utils/format';
import { quoteDayChange, quoteDayChangePct, quoteLabel } from '../../utils/quotes';
import { nextWatchlistSort } from '../../utils/watchlistSort';
import { InstrumentSearch } from '../instruments/InstrumentSearch';
import { useWatchlistRows } from './useWatchlistRows';
import { tone } from './presentation';

const columns = [
  ['price', 'Last', 'last price'], ['change', 'Chg', 'absolute change'], ['changePct', 'Chg%', 'percentage change'],
] as const;

export function WatchlistSidebar({ selectedInstrumentId, onSelectInstrument, onClose, onCollapse }: {
  selectedInstrumentId: string;
  onSelectInstrument: (item: WatchlistItem) => void;
  onClose?: () => void;
  onCollapse?: () => void;
}) {
  const { removing, watchlist, filter, setFilter, sort, setSort, addOpen, setAddOpen, addInput, addButton,
    adding, error, items, refresh, rows, handleAdd, handleRemove } = useWatchlistRows(onSelectInstrument);
  const [filtering, setFiltering] = useState(false);
  const [menu, setMenu] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const filterButton = useRef<HTMLButtonElement>(null);
  const menuPanel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    menuPanel.current?.querySelector('button')?.focus({ preventScroll: true });
    function outside(event: PointerEvent) {
      if (event.target instanceof Node && !menuButton.current?.contains(event.target)
        && !menuPanel.current?.contains(event.target)) setMenu(false);
    }
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [menu]);
  function closeMenu() {
    setMenu(false);
    menuButton.current?.focus();
  }
  return <div className="quote-list" onKeyDown={event => {
    if (event.key !== 'Escape' || event.defaultPrevented) return;
    if (menu) closeMenu();
    else if (addOpen) {
      setAddOpen(false);
      addButton.current?.focus();
    } else if (filtering) {
      setFiltering(false);
      setFilter('');
      filterButton.current?.focus();
    } else return;
    event.preventDefault();
    event.stopPropagation();
  }}>
    <div className="list-tools">
      <button ref={filterButton} aria-label="Filter watchlist" aria-expanded={filtering} onClick={() => {
        setFiltering(!filtering);
        setFilter('');
      }}>Watchlist <ChevronDown aria-hidden="true" /></button>
      <button data-tooltip="Add Instrument" aria-label="Add Instrument" ref={addButton} aria-expanded={addOpen} onClick={() => setAddOpen(!addOpen)}>
        <Plus aria-hidden="true" />
      </button>
      <button data-tooltip={onClose ? 'Close Drawer' : 'Collapse watchlist'} aria-label={onClose ? 'Close Drawer' : 'Collapse watchlist'} onClick={onClose ?? onCollapse}>
        {onClose ? <X aria-hidden="true" /> : <PanelRightClose aria-hidden="true" />}
      </button>
      <button ref={menuButton} data-tooltip="Watchlist menu" aria-label="Watchlist menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>
        <Ellipsis aria-hidden="true" />
      </button>
    </div>
    <div ref={menuPanel} hidden={!menu} inert={!menu} className="list-options"
      onMouseDown={event => event.preventDefault()}
      onBlur={event => {
        if (event.relatedTarget !== menuButton.current && !event.currentTarget.contains(event.relatedTarget)) setMenu(false);
      }}>
      <button onClick={() => { refresh(); watchlist.reload(); closeMenu(); }}><RefreshCw aria-hidden="true" />Refresh quotes</button>
      <button onClick={() => { setSort(null); closeMenu(); }}>Saved order</button>
    </div>
    {addOpen && <InstrumentSearch inputId={addInput} clearOnSelect placeholder="Add ticker or pair…"
      onSelect={instrument => void handleAdd(instrument)} disabled={adding}/>}
    {filtering && <input autoFocus type="search" aria-label="Filter symbols" placeholder="Filter symbols"
      value={filter} onChange={event => setFilter(event.target.value)}/>}
    {error && <p role="alert">{error}</p>}
    {watchlist.error && <p role="alert">{watchlist.data ? 'Showing cached watchlist. ' + watchlist.error : watchlist.error} <button onClick={watchlist.reload}>Retry</button></p>}
    <div className="list-columns">
      <button onClick={() => setSort(null)}>Symbol</button>
      {columns.map(([column, label, description]) => <button key={column} aria-label={'Sort by ' + description}
        aria-pressed={sort?.column === column} onClick={() => setSort(nextWatchlistSort(sort, column))}>
        {label}{sort?.column === column && (sort.direction === 'asc' ? <ArrowUp aria-hidden="true" /> : <ArrowDown aria-hidden="true" />)}
      </button>)}
    </div>
    <div className="list-body">
      {!rows.length && !watchlist.error && <p role="status">{watchlist.loading ? 'Loading watchlist…'
        : items.length ? 'No matching instruments.' : 'Watchlist empty. Use + to add an instrument.'}</p>}
      {rows.map(({ item, key, quote }) => {
        const change = quoteDayChange(quote);
        const digits = item.market === 'crypto' ? pricePrecisionFor(quote?.price, null) : 2;
        const pct = quoteDayChangePct(quote);
        const stale = quote?.is_stale || quote?.freshness === 'stale';
        const listing = item.symbol + ' · ' + item.exchange;
        return <div className="quote-entry" key={key}>
          <button aria-current={key === selectedInstrumentId || undefined}
            aria-label={listing} aria-description={[quoteLabel(quote), formatNumber(quote?.price, digits), formatPercent(pct)].join(', ')}
            data-tooltip={[listing, item.name, quoteLabel(quote)].filter(Boolean).join(' · ')} onClick={() => onSelectInstrument(item)}>
            <span><b className="ticker">{item.symbol}</b>
              {stale && <small role="img" aria-label="Stale quote"><Clock3 aria-hidden="true" /></small>}</span>
            <span>{formatNumber(quote?.price, digits)}</span>
            <span data-tone={tone(change)}>{formatNumber(change, digits)}</span>
            <span data-tone={tone(pct)}>{formatPercent(pct)}</span>
          </button>
          <button className="icon-button" aria-busy={removing.has(key) || undefined} data-tooltip={'Remove ' + listing} aria-label={'Remove ' + listing} onClick={event => void handleRemove(event, item)}><X aria-hidden="true" /></button>
        </div>;
      })}
    </div>
    {!onClose && <SelectedDetails/>}
  </div>;
}

function SelectedDetails() {
  const { instrument, quote, symbol, name, exchange, currency } = useSelectedInstrument();
  if (!instrument) return null;
  const digits = pricePrecisionFor(quote?.last, instrument);
  return <section className="listing-details" aria-label="Selected instrument">
    <div><strong>{symbol}</strong><small>{name}</small></div>
    <small>{exchange} · {quote?.marketStatus || 'Session unknown'}{quote?.isStale && ' · Stale quote'}</small>
    <div><strong>{formatNumber(quote?.last, digits)}</strong> {currency}
      <b data-tone={tone(quote?.change)}>{formatSignedFixed(quote?.change, digits)} {formatPercent(quote?.changePct, 2, true)}</b>
    </div>
    {quote?.observationAt && <small>As of {new Date(quote.observationAt).toLocaleString()}</small>}
    {quote && <dl>{([['Day high', quote.high], ['Day low', quote.low], ['Volume', quote.volume]] as const)
      .map(([label, value]) => value != null && <div key={label}><dt>{label}</dt>
        <dd>{label === 'Volume' ? formatCompact(value) : formatNumber(value, digits)}</dd></div>)}</dl>}
  </section>;
}
