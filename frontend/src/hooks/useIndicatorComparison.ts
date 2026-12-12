import { useEffect, useMemo, useRef, useState } from 'react';
import { reconcileCandles, type ReconciledCandle } from '../components/charts/candleReconcile';
import { comparisonIds, type CatalogLayout } from '../indicators/indicatorCatalog';
import { createComparisonAlignment } from '../indicators/optionalStudies';
import { isDatasetIdentity } from '../services/datasetIdentity';
import { marketService } from '../services/marketService';
import { inspectReplayHistory } from '../services/replayEngine';
import { canonicalInterval } from '../utils/timeframes';

interface Context {
  instrumentId?: string | null;
  currency?: string | null;
  interval: string;
  days: number;
  mode: 'live' | 'replay';
  replayCeiling?: number;
  candles: readonly ReconciledCandle[];
}
interface Load { key: string; rows?: readonly ReconciledCandle[]; error?: string }

export function useIndicatorComparison(layout: CatalogLayout, context: Context) {
  const { instrumentId, currency, interval, days, mode, candles, replayCeiling } = context;
  const { comparison } = layout;
  const enabled = comparisonIds.some(id => layout.entries[id].enabled && layout.entries[id].visible);
  const comparisonId = comparison?.id;
  const referenceCurrency = comparison?.currency?.toUpperCase();
  const compatible = Boolean(currency && referenceCurrency && currency.toUpperCase() === referenceCurrency);
  const replayFirst = mode === 'replay' ? candles[0]?.time : undefined;
  const coverage = replayCeiling && replayFirst ? Math.min(3650, Math.max(days, Math.ceil((replayCeiling / 1000 - replayFirst) / 86400) + 2)) : days;
  const endAt = mode === 'replay' && replayCeiling ? new Date(replayCeiling).toISOString() : undefined;
  const key = JSON.stringify([instrumentId, comparisonId, mode, interval, coverage, referenceCurrency, endAt]);
  const lastFinal = candles[candles.length - (candles.at(-1)?.status === 'forming' ? 2 : 1)];
  const refreshTick = mode === 'live' ? lastFinal?.time : undefined;
  const [load, setLoad] = useState<Load>();
  const frozenPeers = useRef(new Map<string, readonly ReconciledCandle[]>());
  const frozenComparisonId = useRef<string>(undefined);

  useEffect(() => {
    if (mode === 'live' || comparisonId !== frozenComparisonId.current) frozenPeers.current.clear();
    frozenComparisonId.current = comparisonId;
    if (!enabled || !comparisonId || !instrumentId || comparisonId === instrumentId || !compatible
      || (mode === 'replay' && replayFirst === undefined)) return;
    const frozen = frozenPeers.current.get(key);
    if (frozen) { setLoad({ key, rows: frozen }); return; }
    const controller = new AbortController();
    void marketService.getCandles({ instrumentId: comparisonId, interval, days: coverage, endAt }, controller.signal, { timeoutMs: 30_000 })
      .then(response => {
        if (controller.signal.aborted) return;
        if (response.instrument?.instrument_id !== comparisonId || canonicalInterval(response.interval) !== canonicalInterval(interval)
          || !isDatasetIdentity(response.dataset_identity) || response.dataset_identity.price_basis_status === 'pending') {
          throw new Error('The provider did not verify this comparison dataset.');
        }
        const actualCurrency = response.price_metadata?.price_currency ?? response.instrument.price_currency ?? response.instrument.currency;
        if (actualCurrency?.toUpperCase() !== referenceCurrency) throw new Error('The comparison dataset uses a different currency.');
        const reconciled = reconcileCandles({ snapshotCandles: response.candles, interval, market: response.market });
        const { rows } = inspectReplayHistory(reconciled.candles, replayCeiling ?? Date.now());
        if (!rows.length) throw new Error('No comparison candles have verified close times.');
        const snapshot = mode === 'replay' ? rows.map(row => Object.freeze({ ...row })) : rows;
        if (mode === 'replay') frozenPeers.current.set(key, snapshot);
        setLoad({ key, rows: snapshot });
      }).catch(error => {
        if (!controller.signal.aborted) setLoad({ key, error: error instanceof Error ? error.message : 'Comparison candles are unavailable.' });
      });
    return () => controller.abort();
  }, [enabled, comparisonId, instrumentId, compatible, interval, coverage, endAt, key, refreshTick, referenceCurrency,
    mode, replayCeiling, replayFirst]);

  const secondary = enabled && compatible && comparisonId !== instrumentId && load?.key === key ? load : undefined;
  const rows = secondary?.rows;
  const align = useMemo(() => rows ? createComparisonAlignment(rows) : undefined, [rows]);
  const values = useMemo(() => align?.(candles), [align, candles]);
  let status: string | undefined;
  if (enabled) {
    if (!comparisonId) status = 'Choose a comparison symbol in Indicators.';
    else if (instrumentId === comparisonId) status = 'Choose a different comparison symbol.';
    else if (!compatible) status = 'Comparison requires matching quotation currencies.';
    else if (secondary?.error) status = secondary.error;
    else if (!rows) status = 'Loading comparison candles…';
    else if (!values?.some(value => value !== null)) status = 'No aligned, confirmed comparison candles.';
  }
  return { values, status };
}
