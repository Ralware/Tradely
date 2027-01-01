import { useEffect, useMemo, useState } from 'react';
import { marketService } from '../../services/marketService';
import { isDatasetIdentity } from '../../services/datasetIdentity';
import type { CandlesResponse } from '../../types/api';
import { dailyObservations, HISTORY_DAYS } from './analysisHistory';

const NO_CANDLES: CandlesResponse['candles'] = [];

export function useAnalyticsHistory(instrumentId: string, enabled: boolean, revision: number) {
  const [state, setState] = useState<{ id: string; data?: CandlesResponse; error?: string }>();
  const [retry, setRetry] = useState(0);
  const result = state?.id === instrumentId ? state : undefined;
  useEffect(() => {
    if (!instrumentId || !enabled) return;
    const controller = new AbortController();
    const query = { instrumentId, interval: '1d', days: HISTORY_DAYS };
    const cached = marketService.getCachedCandles(query);
    if (cached) setState({ id: instrumentId, data: cached });
    void marketService.getCandles(query, controller.signal).then(data => {
      if (controller.signal.aborted) return;
      if (isDatasetIdentity(data.dataset_identity) && data.dataset_identity.price_basis_status === 'pending') {
        setState({ id: instrumentId, error: 'The historical price basis is being verified.' });
        return;
      }
      setState({ id: instrumentId, data });
    }).catch(() => {
      if (!controller.signal.aborted) {
        setState({ id: instrumentId, data: cached, error: 'Daily history is temporarily unavailable.' });
      }
    });
    return () => controller.abort();
  }, [instrumentId, enabled, revision, retry]);

  const candles = result?.data?.candles ?? NO_CANDLES;
  const observations = useMemo(() => dailyObservations(candles), [candles]);
  return { history: result?.data, observations, loading: !result, error: result?.error,
    retry: () => { setState(undefined); setRetry(value => value + 1); } };
}
