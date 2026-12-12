import { useMemo, useState } from 'react';
import { useWatchlist } from '../../hooks/useWatchlist';
import { useQuotes } from '../../hooks/useQuotes';
import { portfolioService } from '../../services/portfolioService';
import type { Instrument } from '../../types/api';
import { formatNumber, formatPercent } from '../../utils/format';
import { instrumentIdFromLegacy } from '../../utils/navigation';
import { Dialog } from '../common/Dialog';
import { Icon } from '../common/Icon';
import { SymbolSelector } from '../instruments/SymbolSelector';

export function ResearchWatchlist({ instrument, replay, onSelect, onClose }: {
  instrument: Instrument | null; replay: boolean; onSelect: (id: string) => void; onClose: () => void;
}) {
  const watchlist = useWatchlist();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const rows = useMemo(() => (watchlist.data?.items ?? []).map(item => ({
    ...item, instrument_id: item.instrument_id ?? instrumentIdFromLegacy(item.symbol, item.market, item.exchange),
  })), [watchlist.data]);
  const quotes = useQuotes(replay ? [] : rows);
  const active = instrument?.instrument_id;
  async function change(id: string, remove = false) {
    setBusy(true);
    setError(undefined);
    try {
      if (remove) await portfolioService.removeWatchlist({ instrumentId: id });
      else await portfolioService.addWatchlist({ instrument_id: id });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to update the watchlist.');
    } finally { setBusy(false); }
  }

  return <Dialog title="Watchlist" className="research-watchlist" onClose={onClose}>
    <div className="research-watchlist-actions">
      <SymbolSelector label="Add symbol" onSelect={item => void change(item.instrument_id)} />
      {active && !rows.some(row => row.instrument_id === active) && <button type="button" disabled={busy}
        onClick={() => void change(active)}>Add {instrument.symbol}</button>}
      <button type="button" aria-label="Close watchlist" onClick={onClose}><Icon name="close" size={16} /></button>
    </div>
    {(error || watchlist.error) && <p role="alert">{error || watchlist.error}</p>}
    {watchlist.loading && !rows.length && <p role="status">Loading watchlist…</p>}
    {!watchlist.loading && !rows.length && <p>Your watchlist is empty.</p>}
    {replay && <p className="text-terminal-muted">Live quotes are suspended in replay.</p>}
    <ul>
      {rows.map(row => {
        const quote = replay ? undefined : quotes.quotes.get(row.instrument_id);
        return <li key={row.instrument_id} data-active={row.instrument_id === active || undefined}>
          <button className="research-watchlist-row" type="button" aria-current={row.instrument_id === active ? 'true' : undefined}
            onClick={() => onSelect(row.instrument_id)}>
            <span><strong>{row.symbol}</strong><small>{row.exchange}</small></span>
            {!replay && <span className="num"><strong>{formatNumber(quote?.price)}</strong><small>{formatPercent(quote?.day_change_pct)}</small></span>}
          </button>
          <button type="button" disabled={busy} aria-label={'Remove ' + row.symbol} onClick={() => void change(row.instrument_id, true)}>
            <Icon name="trash" size={13} />
          </button>
        </li>;
      })}
    </ul>
  </Dialog>;
}
