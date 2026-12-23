import { useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useQuotes } from '../../hooks/useQuotes';
import { useSelectedInstrument } from '../../contexts/SelectedInstrumentContext';
import { useWatchlist } from '../../hooks/useWatchlist';
import { portfolioService } from '../../services/portfolioService';
import type { Instrument, WatchlistItem } from '../../types/api';
import { cn, formatNumber, formatPercent, formatSignedFixed, toneForNumber } from '../../utils/format';
import { marketStatusLabel, quoteDayChange, quoteDayChangePct, quoteRefFromWatchlist } from '../../utils/quotes';
import { Icon } from '../common/Icon';
import { buildWatchlistRows, nextWatchlistSort, sortWatchlistRows, type WatchlistSort, type WatchlistSortColumn } from '../../utils/watchlistSort';

const SORT_COLUMNS = [
  { column: 'price', label: 'Last' },
  { column: 'change', label: 'Chg' },
  { column: 'changePct', label: 'Chg %' },
] as const satisfies readonly { column: WatchlistSortColumn; label: string }[];
import { EmptyState, ErrorState, LoadingPanel } from '../common/States';
import { InstrumentSearch } from '../instruments/InstrumentSearch';

function toneClass(value: number | null | undefined): string {
  const tone = toneForNumber(value);
  if (tone === 'positive') return 'text-terminal-green';
  if (tone === 'negative') return 'text-terminal-red';
  return 'text-terminal-muted';
}

export function AnalysisWatchlist({
  selectedInstrumentId,
  onSelectInstrument,
  onClose,
  onCollapse,
}: {
  selectedInstrumentId: string;
  onSelectInstrument: (item: WatchlistItem) => void;
  onClose?: () => void;
  onCollapse?: () => void;
}) {
  const watchlist = useWatchlist();
  const selected = useSelectedInstrument();
  const [filter, setFilter] = useState('');
  const [sort, setSort] = useState<WatchlistSort | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const addInput = useId();
  const addButton = useRef<HTMLButtonElement>(null);

  useLayoutEffect(() => {
    if (addOpen) document.getElementById(addInput)?.focus();
  }, [addOpen, addInput]);
  const [adding, setAdding] = useState(false);
  const pendingAdd = useRef(false);
  const pendingRemovals = useRef(new Set<string>());
  const [error, setError] = useState<string | null>(null);

  const items = useMemo(() => watchlist.data?.items ?? [], [watchlist.data]);
  const refs = useMemo(() => items.map(quoteRefFromWatchlist), [items]);
  const { quotes, refresh } = useQuotes(refs);
  const rows = useMemo(() => {
    const query = filter.trim().toLowerCase();
    const matched = buildWatchlistRows(items, quotes).filter(({ item }) =>
      [item.symbol, item.exchange, item.name, item.display_name].some(value => value?.toLowerCase().includes(query)));
    return sort ? sortWatchlistRows(matched, sort.column, sort.direction) : matched;
  }, [filter, items, quotes, sort]);

  async function handleAdd(instrument: Instrument) {
    if (pendingAdd.current) return;
    pendingAdd.current = true;
    setAdding(true);
    setError(null);
    try {
      await portfolioService.addWatchlist({
        symbol: instrument.symbol,
        market: instrument.market,
        exchange: instrument.exchange,
        display_name: instrument.name ?? instrument.display_name ?? instrument.symbol,
        instrument_id: instrument.instrument_id,
      });
      setAddOpen(false);
      addButton.current?.focus();
      watchlist.reload();
      // Also automatically select the added instrument
      onSelectInstrument({
        id: 0,
        symbol: instrument.symbol,
        market: instrument.market,
        exchange: instrument.exchange,
        display_name: instrument.name ?? instrument.symbol,
        created_at: new Date().toISOString(),
        instrument_id: instrument.instrument_id,
      });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not add instrument');
    } finally {
      pendingAdd.current = false;
      setAdding(false);
    }
  }

  async function handleRemove(e: React.MouseEvent, item: WatchlistItem) {
    e.stopPropagation();
    const key = item.instrument_id ?? [item.market, item.exchange, item.symbol].join(':');
    if (pendingRemovals.current.has(key)) return;
    pendingRemovals.current.add(key);
    try {
      await portfolioService.removeWatchlist({
        instrumentId: item.instrument_id,
        symbol: item.symbol,
        market: item.market,
        exchange: item.exchange,
      });
      setError(null);
      watchlist.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not remove instrument');
    } finally {
      pendingRemovals.current.delete(key);
    }
  }

  return (
    <div className="flex h-full flex-col bg-terminal-panel text-terminal-text">
      {/* Header */}
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-terminal-border px-3">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold tracking-wide text-terminal-text">Watchlist</span>
          <span className="inline-flex h-5 min-w-[20px] items-center justify-center rounded border border-terminal-border bg-terminal-panelAlt px-1 text-2xs font-semibold text-terminal-muted">
            {items.length}
          </span>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => {
              watchlist.reload();
              refresh();
            }}
            aria-label="Refresh Watchlist"
            className="flex h-6 w-6 items-center justify-center rounded text-terminal-muted transition-colors hover:bg-terminal-hover hover:text-terminal-text"
          >
            <Icon name="refresh" size={12} />
          </button>
          <button
            type="button"
            ref={addButton}
            onClick={() => setAddOpen((value) => !value)}
            aria-expanded={addOpen}
            aria-controls={`${addInput}-panel`}
            aria-label="Add Instrument"
            className={cn(
              'flex h-6 w-6 items-center justify-center rounded text-terminal-muted transition-colors hover:bg-terminal-hover hover:text-terminal-text',
              addOpen && 'bg-[image:var(--surface-selected)] text-terminal-accent',
            )}
          >
            <Icon name="plus" size={13} />
          </button>
          {onCollapse && <button type="button" onClick={onCollapse} aria-label="Collapse watchlist"
            aria-controls="analytics-watchlist" aria-expanded="true"
            className="analytics-toolbar-action"><Icon name="sidebar" size={15} /></button>}
          {onClose ? (
            <button
              type="button"
              onClick={onClose}
              aria-label="Close Drawer"
              className="analytics-watchlist-close flex h-6 w-6 items-center justify-center rounded text-terminal-muted transition-colors hover:bg-terminal-hover hover:text-terminal-text"
            >
              <Icon name="close" size={13} />
            </button>
          ) : null}
        </div>
      </div>

      <div id={`${addInput}-panel`} className="tv-analysis-disclosure" data-expanded={addOpen} inert={!addOpen}>
        <div>
          <div className="border-b border-terminal-border p-2">
            <InstrumentSearch inputId={addInput} clearOnSelect placeholder="Add ticker or pair..."
              onSelect={(instrument) => void handleAdd(instrument)}
              inputClassName="h-7 text-2xs" disabled={adding || !addOpen} />
            {error && addOpen ? <p className="mt-1 text-2xs text-terminal-red">{error}</p> : null}
          </div>
        </div>
      </div>

      {error && !addOpen ? (
        <p role="alert" className="border-b border-terminal-borderSoft px-2.5 py-1 text-2xs text-terminal-red">{error}</p>
      ) : null}
      {watchlist.error && watchlist.data ? (
        <div role="status" className="border-b border-terminal-border px-2.5 py-1 text-2xs text-terminal-muted">
          Cached watchlist · <button type="button" className="underline" onClick={watchlist.reload}>Retry</button>
        </div>
      ) : null}

      <div className="analytics-watchlist-filter">
        <Icon name="search" size={13} />
        <input type="search" aria-label="Filter analytics watchlist" placeholder="Filter symbols" value={filter}
          onChange={event => setFilter(event.target.value)} />
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto [scrollbar-gutter:stable]">
        <div className="analytics-watchlist-labels">
          <span>Symbol</span>
          {SORT_COLUMNS.map(({ column, label }) => <button type="button" key={column}
            aria-label={label === 'Last' ? 'Sort by last price' : label === 'Chg' ? 'Sort by absolute change' : 'Sort by percentage change'}
            aria-pressed={sort?.column === column} onClick={() => setSort(value => nextWatchlistSort(value, column))}>
            {label}{sort?.column === column ? sort.direction === 'asc' ? ' ↑' : ' ↓' : ''}
          </button>)}
        </div>
        {watchlist.loading && !watchlist.data ? (
          <LoadingPanel className="p-3" label="Loading Watchlist" rows={6} />
        ) : watchlist.error && !watchlist.data ? (
          <ErrorState className="m-2" message={watchlist.error} onRetry={watchlist.reload} />
        ) : items.length === 0 ? (
          <EmptyState
            className="m-2"
            title="Watchlist Empty"
            description="Use Add Instrument to build your watchlist."
            icon="portfolio"
          />
        ) : rows.length === 0 ? (
          <p role="status" className="analytics-section-note px-3">No matching instruments.</p>
        ) : (
          rows.map(({ item, key, quote }) => {
            const isSelected =
              key === selectedInstrumentId ||
              item.symbol === selectedInstrumentId ||
              (item.instrument_id && item.instrument_id === selectedInstrumentId);
            const dayChange = quoteDayChange(quote);
            const dayChangePct = quoteDayChangePct(quote);
            const digits = quote?.price != null && quote.price > 0 && quote.price < 1 ? 6 : 2;

            return (
              <div key={key} className={cn(
                'group flex min-w-0 items-center gap-0.5 border-b border-l-2 border-b-terminal-border pr-1 transition-colors',
                isSelected ? 'border-l-terminal-accent bg-[image:var(--surface-selected)]' : 'border-l-transparent hover:bg-terminal-hover',
              )}>
                <button type="button" aria-label={`Open analysis for ${item.symbol}`}
                  aria-description={['Last price ' + formatNumber(quote?.price, digits),
                    'Change ' + formatSignedFixed(dayChange, digits), 'Percentage change ' + formatPercent(dayChangePct, 2, true)].join('. ')}
                  aria-current={isSelected ? 'true' : undefined} onClick={() => onSelectInstrument(item)}
                  className="analytics-watchlist-row focus-visible:outline-offset-[-2px]">
                  <span className="min-w-0 truncate">
                    <span className={cn('block truncate text-xs font-semibold', isSelected && 'text-terminal-accent')}>
                      {item.symbol}
                    </span>

                  </span>
                  <span className="num whitespace-nowrap text-right text-xs font-medium">
                    {quote?.price !== null && quote?.price !== undefined
                      ? formatNumber(quote.price, digits) : '—'}
                  </span>
                  <span className={cn('num whitespace-nowrap text-right text-2xs font-medium', toneClass(dayChange))}>
                    {formatSignedFixed(dayChange, digits)}
                  </span>
                  <span className={cn('num whitespace-nowrap text-right text-2xs font-medium', toneClass(dayChangePct))}>
                    {formatPercent(dayChangePct, 2, true)}
                  </span>
                </button>
                <button type="button" onClick={(event) => void handleRemove(event, item)}
                  aria-label={`Remove ${item.symbol} from watchlist`}
                  className="tv-watchlist-remove flex h-5 w-5 shrink-0 items-center justify-center rounded text-terminal-muted opacity-0 hover:bg-terminal-hover hover:text-terminal-red group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 max-sm:opacity-100">
                  <Icon name="close" size={11} />
                </button>
              </div>
            );
          })
        )}
      </div>
      {selected.instrumentId && <div className="analytics-watchlist-details">
        <strong>{selected.name && selected.name !== selected.symbol ? selected.name : selected.symbol}</strong>
        <span>{selected.exchange} · {selected.currency}</span>
        <span>{marketStatusLabel(selected.quote?.marketStatus)}{selected.quote?.isStale && ' · Stale quote'}</span>
      </div>}
    </div>
  );
}
