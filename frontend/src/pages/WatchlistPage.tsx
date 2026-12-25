import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuotes } from '../hooks/useQuotes';
import { useWatchlist } from '../hooks/useWatchlist';
import { portfolioService } from '../services/portfolioService';
import { sparklineService } from '../services/sparklineService';
import type { Instrument, WatchlistItem } from '../types/api';
import { instrumentIdFromLegacy, instrumentPath } from '../utils/navigation';
import { quoteRefFromWatchlist } from '../utils/quotes';
import { nextWatchlistSort, watchlistItemKey } from '../utils/watchlistSort';
import type { WatchlistSort } from '../utils/watchlistSort';
import { Button } from '../components/common/Button';
import { Dialog } from '../components/common/Dialog';
import { Icon } from '../components/common/Icon';
import { PageHeader } from '../components/common/PageHeader';
import { EmptyState, ErrorState, Notice } from '../components/common/States';
import { WatchlistTable } from '../components/tables/WatchlistTable';
import { InstrumentSearch } from '../components/instruments/InstrumentSearch';
import '../styles/workspaces.css';

export function WatchlistPage() {
  const navigate = useNavigate();
  const watchlist = useWatchlist();

  const [sparklines, setSparklines] = useState<Map<string, number[]>>(new Map());
  const [removing, setRemoving] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [addSearchSession, setAddSearchSession] = useState(0);
  const [addingError, setAddingError] = useState<string | null>(null);
  const [watchlistSort, setWatchlistSort] = useState<WatchlistSort | null>(null);
  const [filter, setFilter] = useState('');
  const [sparklineRefresh, setSparklineRefresh] = useState(0);
  const consumedSparklineRefresh = useRef(0);
  const [adding, setAdding] = useState(false);
  const addPending = useRef(false);
  const removalPending = useRef(false);

  const watchlistItems = useMemo(() => watchlist.data?.items ?? [], [watchlist.data]);
  const watchlistRefs = useMemo(
    () => watchlistItems.map(quoteRefFromWatchlist),
    [watchlistItems],
  );
  const { quotes: watchlistQuotes, refresh: refreshQuotes } = useQuotes(watchlistRefs);
  const displayedItems = useMemo(() => {
    const query = filter.trim().toLowerCase();
    return query ? watchlistItems.filter((item) =>
      [item.symbol, item.name, item.display_name, item.exchange]
        .some((value) => value?.toLowerCase().includes(query)),
    ) : watchlistItems;
  }, [filter, watchlistItems]);

  // 24-hour hourly sparklines are cached outside React, so revisiting the page
  // reuses the series instead of re-requesting candles for every instrument.
  useEffect(() => {
    sparklineService.prune(watchlistItems);
    if (watchlistItems.length === 0) {
      setSparklines(new Map());
      return undefined;
    }
    let cancelled = false;
    const force = sparklineRefresh !== consumedSparklineRefresh.current;
    consumedSparklineRefresh.current = sparklineRefresh;
    const cached = sparklineService.getSnapshot(watchlistItems);
    if (cached.size > 0) {
      setSparklines(cached);
    }
    void sparklineService.loadMany(watchlistItems, { force }).then((snapshot) => {
      if (!cancelled) setSparklines(snapshot);
    });
    return () => {
      cancelled = true;
    };
  }, [watchlistItems, sparklineRefresh]);

  async function handleRemove(item: WatchlistItem) {
    if (removalPending.current) return;
    removalPending.current = true;
    setActionError(null);
    const key = watchlistItemKey(item);
    setRemoving(key);
    try {
      await portfolioService.removeWatchlist({
        instrumentId: item.instrument_id,
        symbol: item.symbol,
        market: item.market,
        exchange: item.exchange,
      });
      watchlist.reload();
    } catch (caught) {
      setActionError(caught instanceof Error ? caught.message : 'Could not remove instrument');
    } finally {
      removalPending.current = false;
      setRemoving(null);
    }
  }

  async function handleAdd(instrument: Instrument) {
    if (addPending.current) return;
    addPending.current = true;
    setAdding(true);
    setAddingError(null);
    try {
      await portfolioService.addWatchlist({
        symbol: instrument.symbol,
        market: instrument.market,
        exchange: instrument.exchange,
        display_name: instrument.name ?? instrument.display_name ?? instrument.symbol,
        instrument_id: instrument.instrument_id,
      });
      setAddModalOpen(false);
      watchlist.reload();
    } catch (caught) {
      setAddingError(caught instanceof Error ? caught.message : 'Could not add instrument');
    } finally {
      addPending.current = false;
      setAdding(false);
    }
  }

  const handleRowClick = useCallback((item: WatchlistItem, workspace: '/analysis' | '/superview' = '/analysis') => {
    const id = item.instrument_id ?? instrumentIdFromLegacy(item.symbol, item.market, item.exchange);
    void navigate(instrumentPath({ instrument_id: id, market: item.market }, { workspace }));
  }, [navigate]);

  function handleRefreshAll() {
    watchlist.reload();
    refreshQuotes();
    setSparklineRefresh((current) => current + 1);
  }

  return (
    <div className="app-page workstation-page">
      <PageHeader
        title="Watchlist"
        actions={
          <>
            <Button
              onClick={handleRefreshAll}
              aria-label="Refresh watchlist data"
              className="min-h-[30px] w-[30px] !px-0"
              icon="refresh"
              iconSize={20}
              loading={watchlist.refreshing}
            />
            <Button
              size="sm"
              variant="primary"
              className="min-h-[30px]"
              icon="plus"
              onClick={() => {
                setAddingError(null);
                setAddSearchSession((current) => current + 1);
                setAddModalOpen(true);
              }}
            >
              Add Instrument
            </Button>
          </>
        }
      />

      {actionError ? (
        <Notice tone="negative" className="mb-3">
          {actionError}
        </Notice>
      ) : null}

      <section className="panel-surface watchlist-panel" aria-label="Tracked instruments">
        <div className="workstation-toolbar">
          <label className="workstation-filter">
            <Icon name="search" size={14} aria-hidden="true" />
            <span className="sr-only">Filter watchlist</span>
            <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter instruments" />
          </label>
          <span className="num text-right text-2xs text-terminal-muted" role="status">
            {watchlist.refreshing ? 'Refreshing quotes and watchlist…' :
              watchlist.data ? `${displayedItems.length} of ${watchlistItems.length} instruments` : 'Tracked instruments'}
          </span>
        </div>
        {watchlist.error && watchlist.data ? (
          <Notice tone="warning" className="m-3">Showing the last available watchlist. {watchlist.error}</Notice>
        ) : null}
        {watchlist.loading && !watchlist.data ? (
          <div className="watchlist-table-loading" role="status">
            <span className="sr-only">Loading Watchlist</span>
            <div className="watchlist-table-loading-header" aria-hidden="true">Symbol</div>
            {Array.from({ length: 8 }, (_, row) => (
              <div className="watchlist-table-loading-row" key={row} aria-hidden="true">
                <span className="skeleton-block h-3 w-24" />
                <span className="skeleton-block h-3 w-14" />
                <span className="skeleton-block h-3 w-14" />
                <span className="skeleton-block h-3 w-14" />
              </div>
            ))}
          </div>
        ) : watchlist.error && !watchlist.data ? (
          <ErrorState className="m-3" message={watchlist.error} onRetry={watchlist.reload} />
        ) : filter.trim() && !displayedItems.length && watchlistItems.length ? (
          <EmptyState className="m-3" title="No matching instruments" action={<Button onClick={() => setFilter('')}>Clear filter</Button>} />
        ) : (
          <WatchlistTable
            items={displayedItems}
            quotes={watchlistQuotes}
            sparklines={sparklines}
            sort={watchlistSort}
            onSort={(column) => setWatchlistSort((current) => nextWatchlistSort(current, column))}
            removing={removing}
            onRemove={(item) => void handleRemove(item)}
            onRowClick={handleRowClick}
            onSuperView={item => handleRowClick(item, '/superview')}
          />
        )}
      </section>

      <Dialog title="Add to Watchlist" initialFocus="input" open={addModalOpen} busy={adding} onClose={() => setAddModalOpen(false)}>
            {addingError ? (
              <Notice tone="negative" className="mb-3">
                {addingError}
              </Notice>
            ) : null}

            <div className="mt-2">
              <InstrumentSearch
                key={addSearchSession}
                disabled={adding || !addModalOpen}
                placeholder="Enter ticker (e.g. AAPL, RELIANCE, BTCUSDT) or company"
                onSelect={(instrument) => void handleAdd(instrument)}
              />
            </div>

            <div className="mt-4 flex justify-end">
              <Button size="sm" variant="ghost" disabled={adding} onClick={() => setAddModalOpen(false)}>
                Cancel
              </Button>
            </div>
      </Dialog>
    </div>
  );
}
