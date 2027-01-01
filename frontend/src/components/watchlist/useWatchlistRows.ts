import { useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useQuotes } from '../../hooks/useQuotes';
import { useWatchlist } from '../../hooks/useWatchlist';
import { portfolioService } from '../../services/portfolioService';
import type { Instrument, WatchlistItem } from '../../types/api';
import { quoteRefFromWatchlist } from '../../utils/quotes';
import { buildWatchlistRows, sortWatchlistRows, type WatchlistSort } from '../../utils/watchlistSort';

export function useWatchlistRows(onSelectInstrument: (item: WatchlistItem) => void) {
  const watchlist = useWatchlist();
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
  const [removing, setRemoving] = useState(new Set<string>());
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
      const added = await portfolioService.addWatchlist({
        symbol: instrument.symbol,
        market: instrument.market,
        exchange: instrument.exchange,
        display_name: instrument.name ?? instrument.display_name ?? instrument.symbol,
        instrument_id: instrument.instrument_id,
      });
      setAddOpen(false);
      addButton.current?.focus();
      watchlist.reload();
      setFilter('');
      onSelectInstrument(added);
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
    setRemoving(new Set(pendingRemovals.current));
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
      setRemoving(new Set(pendingRemovals.current));
    }
  }

  return { removing, watchlist, filter, setFilter, sort, setSort, addOpen, setAddOpen, addInput, addButton, adding, error, items, refresh, rows, handleAdd, handleRemove };
}
