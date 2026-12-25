import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import type { SeriesMarker, Time } from 'lightweight-charts';
import type { BacktestTrade, Candle, Transaction } from '../../types/api';
import { backtestService } from '../../services/backtestService';
import { formatNumber } from '../../utils/format';
import tokens from '../../styles/tokens.json';
import { Button } from '../common/Button';
import { Notice } from '../common/States';

const PositionChart = lazy(() => import('../portfolio/PositionChart').then(module => ({ default: module.PositionChart })));
const NO_TRANSACTIONS: Transaction[] = [];
const priceWindows = new Map<string, Candle[]>();

function savedWindow(identity: string, anchor: string | undefined, signal: AbortSignal) {
  const key = identity + '/' + (anchor ?? '');
  const existing = priceWindows.get(key);
  if (existing) return Promise.resolve(existing);
  return backtestService.prices(identity, anchor, signal).then(({ candles }) => {
    if (!signal.aborted) {
      if (priceWindows.size >= 6) priceWindows.delete(priceWindows.keys().next().value!);
      priceWindows.set(key, candles);
    }
    return candles;
  });
}

export function ExperimentPriceChart({ identity, trade, intraday, precision }: {
  identity: string; trade?: BacktestTrade; intraday: boolean; precision: number;
}) {
  const [window, setWindow] = useState<'signal' | 'entry' | 'exit'>('entry');
  const [data, setData] = useState<{ anchor?: string; candles: Candle[] }>();
  const [error, setError] = useState('');
  const anchor = window === 'signal' ? trade?.signal_time : window === 'exit'
    ? trade?.exit_observation : trade?.entry_observation ?? trade?.entry_time;
  const exitAnchor = trade?.exit_observation;
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof globalThis.setTimeout> | undefined;
    void savedWindow(identity, anchor, controller.signal).then(candles => {
      if (controller.signal.aborted) return;
      setData({ anchor, candles });
      setError('');
      if (exitAnchor && anchor !== exitAnchor && !priceWindows.has(identity + '/' + exitAnchor)) {
        timer = globalThis.setTimeout(() => void savedWindow(identity, exitAnchor, controller.signal).catch(() => {}), 300);
      }
    }).catch((failure: unknown) => {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Saved price history unavailable.');
    });
    return () => { controller.abort(); globalThis.clearTimeout(timer); };
  }, [identity, anchor, exitAnchor]);
  const markers = useMemo(() => {
    if (!trade || !data) return [];
    const times = new Set(data.candles.map(candle => Date.parse(candle.timestamp)));
    const long = trade.direction === 'LONG';
    const entries: [string | undefined, string, SeriesMarker<Time>['shape'], string][] = [
      [trade.signal_time, 'Signal', 'circle', tokens.colors.muted],
      [trade.entry_observation ?? trade.entry_time, long ? 'Long entry' : 'Short entry',
        long ? 'arrowUp' : 'arrowDown', long ? tokens.colors.green : tokens.colors.red],
      [trade.exit_observation, trade.exit_reason.replaceAll('_', ' '), 'circle', tokens.colors.amber],
    ];
    return entries.flatMap(([iso, text, shape, color]): SeriesMarker<Time>[] => {
      const stamp = iso ? Date.parse(iso) : NaN;
      return times.has(stamp) ? [{ time: (stamp / 1000) as Time, text, position: 'aboveBar', shape, color }] : [];
    }).sort((a, b) => Number(a.time) - Number(b.time));
  }, [trade, data]);

  return <div className="space-y-2">
    {trade && <>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span>{trade.direction} · {trade.exit_reason.replaceAll('_', ' ')}</span>
        {(['signal', 'entry', 'exit'] as const).map(value => <Button key={value}
          aria-pressed={window === value} onClick={() => setWindow(value)}>Show {value}</Button>)}
      </div>
      <p className="text-xs text-terminal-muted">
        Initial stop {formatNumber(trade.initial_stop, precision)} · Gross P&amp;L {formatNumber(trade.gross_pnl)}
        {' · '}Net P&amp;L {formatNumber(trade.net_pnl)} · R-multiple {formatNumber(trade.r_multiple)}
        {' · '}Holding hours {formatNumber(trade.holding_hours)}
      </p>
      {!trade.exit_time && trade.exit_earliest && <p className="text-xs text-terminal-muted">
        Exit observed between {trade.exit_earliest} and {trade.exit_latest}.
      </p>}
    </>}
    {error ? <Notice tone="warning">{error}</Notice> : data?.anchor === anchor && data ? (
      <Suspense fallback={<p role="status">Preparing price chart…</p>}>
        <PositionChart candles={data.candles} transactions={NO_TRANSACTIONS} eventMarkers={markers}
          intraday={intraday} historical marketPrice={null} pricePrecision={precision} ariaLabel="Saved backtest price chart" />
      </Suspense>
    ) : <p role="status">Loading saved prices…</p>}
  </div>;
}
