import { useEffect, useMemo, useRef, useState } from 'react';
import { parseTimestampToEpochSeconds } from '../components/charts/liveCandleUtils';
import { reconcileCandles } from '../components/charts/candleReconcile';
import type { Candle, CandlesResponse, Instrument, PriceMetadata } from '../types/api';
import { marketService } from '../services/marketService';
import { snapshotStore, type PreparedSnapshot } from '../services/snapshotStore';
import { snapshotDatabase } from '../services/snapshotDatabase';
import { subscribeLiveCandles, type LiveObservation } from '../services/liveCandleSubscription';
import { isDatasetIdentity, readDataset, sameDataset, samePolicy, type DatasetIdentity } from '../services/datasetIdentity';
import { upgradeReplaySnapshot } from '../services/replayHistoryMetadata';
import { inspectReplayHistory } from '../services/replayEngine';
import { isTimestampFresh } from '../utils/freshness';

export interface ChartHistory {
  identity?: DatasetIdentity;
  finalized?: boolean;
  candles: Candle[];
  forming?: Candle | null;
  priceMetadata?: PriceMetadata | null;
  freshness: string;
  truncated: boolean;
  coverage?: [number, number];
  source: string;
}

const EMPTY: Candle[] = [];
const NO_OBSERVATION: LiveObservation = { state: null, error: false };

function fromSnapshot(snapshot: PreparedSnapshot | undefined, instrument: Instrument, interval: string): ChartHistory | undefined {
  if (!snapshot || snapshot.interval !== interval || snapshot.provenance?.instrument_id !== instrument.instrument_id
    || !Array.isArray(snapshot.analysis?.candles) || !snapshot.analysis.candles.length) return;
  return {
    candles: snapshot.analysis.candles,
    identity: isDatasetIdentity(snapshot.provenance) ? snapshot.provenance : undefined,
    finalized: snapshot.analysis.last_candle_confirmed !== false, source: snapshot.analysis.source,
    freshness: snapshot.analysis.is_stale ? 'stale' : 'cached',
    truncated: Boolean(snapshot.analysis.history_truncated), coverage: snapshot.provenance.requested_coverage,
    priceMetadata: snapshot.price_metadata,
  };
}

function fromMarket(response: CandlesResponse | undefined, instrument: Instrument, interval: string): ChartHistory | undefined {
  if (!response || response.instrument?.instrument_id !== instrument.instrument_id || response.exchange !== instrument.exchange
    || response.interval !== interval || !Array.isArray(response.candles)) return;
  return {
    candles: response.candles,
    identity: isDatasetIdentity(response.dataset_identity) ? response.dataset_identity : undefined,
    finalized: response.last_candle_confirmed !== false, source: response.source,
    freshness: response.is_stale ? 'stale' : response.freshness, truncated: response.history_truncated,
    coverage: response.requested_coverage, priceMetadata: response.price_metadata, forming: response.forming_candle,
  };
}

function covers(history: ChartHistory, days: number): boolean {
  if (history.truncated) return true;
  const requested = Date.now() - days * 86_400_000;
  const first = history.coverage?.[0] ?? Date.parse(history.candles[0]?.timestamp ?? '');
  return first <= requested + 2 * 86_400_000;
}

export function useChartCandles(instrument: Instrument | null, interval: string, days: number, enabled: boolean) {
  const id = instrument?.instrument_id ?? '';
  const key = id + '\u0000' + interval;
  const query = useMemo(() => ({ instrumentId: id, interval, days }), [id, interval, days]);
  const cached = useMemo(() => enabled && instrument ? (
    fromMarket(marketService.getCachedCandles(query), instrument, interval)
    ?? fromSnapshot(snapshotStore.getSnapshot(id, interval), instrument, interval)
  ) : undefined, [enabled, id, instrument, interval, query]);
  const [validated, setValidated] = useState<{ key: string; identity: DatasetIdentity }>();
  const [loaded, setLoaded] = useState<{ key: string; history: ChartHistory }>();
  const [load, setLoad] = useState<{ key: string; days: number; loading: boolean; error?: string }>();
  const [retry, setRetry] = useState<{ key: string; attempt: number }>();
  const attempt = retry?.key === key ? retry.attempt : 0;
  const [observed, setObserved] = useState<{ key: string; value: LiveObservation }>();
  const [rejected, setRejected] = useState<{ key: string; identity: DatasetIdentity }>();
  const candidate = loaded?.key === key ? loaded.history : cached;
  const displayed = useRef(candidate);
  displayed.current = candidate;
  const history = candidate && (rejected?.key !== key || !sameDataset(candidate.identity, rejected.identity)) ? candidate : undefined;
  const observation = enabled && observed?.key === key ? observed.value : NO_OBSERVATION;
  const poll = observation.state;
  const pollIdentity = poll?.datasetIdentity;
  const incompatible = Boolean(history?.identity && isDatasetIdentity(pollIdentity)
    && (!samePolicy(history.identity, pollIdentity) || history.identity.action_basis_revision !== pollIdentity.action_basis_revision
      || pollIdentity.price_basis_status === 'pending'));
  const needsRefresh = Boolean(incompatible || (history?.identity && pollIdentity
    && history.identity.dataset_revision < pollIdentity.dataset_revision
    && !poll?.candles.some(candle => parseTimestampToEpochSeconds(candle.timestamp) === parseTimestampToEpochSeconds(history.candles.at(-1)?.timestamp))));
  const refreshKey = needsRefresh ? JSON.stringify(pollIdentity) : '';

  useEffect(() => {
    if (!id || !enabled) return;
    return subscribeLiveCandles(id, instrument!.market, interval, value => setObserved({ key, value }));
  }, [enabled, id, instrument, interval, key]);

  useEffect(() => {
    if (!instrument || !enabled) return;
    const controller = new AbortController();
    const current = () => !controller.signal.aborted;
    function commit(result: ChartHistory, verified = false) {
      if (current()) {
        setRejected(undefined);
        setLoaded({ key, history: result });
        if (verified) setValidated(result.identity ? { key, identity: result.identity } : undefined);
      }
    }
    async function fetchHistory() {
      if (!instrument) return;
      setLoad({ key, days, loading: true });
      let initial = displayed.current ?? undefined;
      if (!initial) {
        const local = await snapshotDatabase.get(id, interval).catch(() => undefined);
        initial = fromSnapshot(local?.payload, instrument, interval);
        if (initial) commit(initial);
      }
      if (!current()) return;
      if (initial?.identity && !attempt && !refreshKey) {
        try {
          const expected = await readDataset(id, interval);
          if (!current()) return;
          if (sameDataset(initial.identity, expected)) setValidated({ key, identity: expected });
          if (sameDataset(initial.identity, expected) && covers(initial, days)
            && initial.candles.every(row => parseTimestampToEpochSeconds(row.expected_close_at) !== null)
            && isTimestampFresh(initial.candles.at(-1)?.timestamp, instrument.market, interval)) {
            setLoad({ key, days, loading: false });
            return;
          }
          if (!samePolicy(initial.identity, expected) || initial.identity.action_basis_revision !== expected.action_basis_revision
            || expected.price_basis_status === 'pending') setRejected({ key, identity: initial.identity });
        } catch {
          // The candle endpoint can still serve a verified historical revision.
        }
      }
      if (!current()) return;
      const needsMetadata = initial && (!initial.identity || initial.finalized === false
        || initial.candles.some(row => parseTimestampToEpochSeconds(row.expected_close_at) === null));
      const response = await marketService.getCandles(query, controller.signal, { force: Boolean(refreshKey || attempt || needsMetadata) });
      if (!current()) return;
      const next = fromMarket(response, instrument, interval);
      if (!next) throw new Error('Historical price basis is unavailable or the dataset identity changed.');
      commit(next, true);
      if (needsMetadata && next.identity && next.finalized !== false) {
        void upgradeReplaySnapshot(id, interval, next.identity, next.candles, controller.signal).catch(() => {
          // Replay remains available in memory if persistent browser storage is unavailable.
        });
      }
      setLoad({ key, days, loading: false });
    }
    void fetchHistory().catch(error => {
      if (current()) setLoad({ key, days, loading: false, error: error instanceof Error ? error.message : 'History unavailable.' });
    });
    return () => controller.abort();
  }, [attempt, cached, days, enabled, id, instrument, interval, key, query, refreshKey]);

  const finalHistory = incompatible || history?.identity?.price_basis_status === 'pending' ? undefined : history;
  const accepted = Boolean(finalHistory?.identity && poll && isDatasetIdentity(pollIdentity) && pollIdentity.price_basis_status !== 'pending'
    && samePolicy(finalHistory.identity, pollIdentity) && finalHistory.identity.action_basis_revision === pollIdentity.action_basis_revision
    && pollIdentity.dataset_revision >= finalHistory.identity.dataset_revision);
  const tail = accepted ? poll?.candles : undefined;
  const live = accepted ? poll?.formingCandle : null;
  // No live rows can enter replay. With no poll tail, both consumers need
  // exactly the same validated, sorted snapshot. Forming data is handled below.
  const snapshot = finalHistory?.candles ?? EMPTY;
  const replayBars = useMemo(() => reconcileCandles({
    snapshotCandles: snapshot, interval, market: instrument?.market,
    now: 0,
  }), [snapshot, interval, instrument?.market]);
  const confirmed = useMemo(() => tail?.length ? reconcileCandles({
    snapshotCandles: snapshot, polledCandles: tail, interval, market: instrument?.market,
  }) : replayBars, [snapshot, instrument?.market, interval, tail, replayBars]);
  const finalTail = useMemo(() => confirmed.latestFinalized ? [confirmed.latestFinalized] : [], [confirmed]);
  const currentBar = useMemo(() => reconcileCandles({
    snapshotCandles: finalTail, formingCandle: live, interval, market: instrument?.market,
    now: Math.floor(((poll?.receivedAt ?? Date.now()) + (poll?.clockOffset ?? 0)) / 1000),
  }).forming, [finalTail, instrument?.market, interval, live, poll?.clockOffset, poll?.receivedAt]);
  const currentLoad = load?.key === key && load.days === days ? load : undefined;

  const replayIdentity = finalHistory?.identity && validated?.key === key
    && sameDataset(finalHistory.identity, validated.identity) ? finalHistory.identity : undefined;
  const replayDiagnostics = useMemo(() => {
    const result = inspectReplayHistory(replayBars.candles, Date.now());
    return { historicalCount: finalHistory?.candles.length ?? 0, eligible: result.rows.length,
      rejected: result.rejected + replayBars.diagnostics.rejected.length, missingClose: result.missingClose,
      invalidTimestamp: result.invalidTimestamp + replayBars.diagnostics.rejected.filter(row => row.reason === 'INVALID_TIMESTAMP').length,
      first: result.closeTimes[0], last: result.closeTimes.at(-1) };
  }, [replayBars, finalHistory?.candles.length]);
  const loading = Boolean(id && (!currentLoad || currentLoad.loading));
  const replayGate = loading ? { kind: 'preparing' as const, reason: 'Preparing replay history…' }
    : !id ? { kind: 'disabled' as const, reason: 'Select a supported instrument to start replay.' }
    : currentLoad?.error ? { kind: 'unavailable' as const, reason: currentLoad.error }
    : incompatible || history?.identity?.price_basis_status === 'pending'
      ? { kind: 'unavailable' as const, reason: 'The historical price basis is being revalidated.' }
    : !finalHistory?.candles.length ? { kind: 'unavailable' as const, reason: 'The backend returned no historical candles.' }
    : !replayIdentity ? { kind: 'unavailable' as const, reason: 'The backend did not verify the historical dataset identity.' }
    : finalHistory.finalized === false ? { kind: 'unavailable' as const, reason: 'The backend did not confirm the historical candles were finalized.' }
    : replayDiagnostics.eligible < 2 ? { kind: 'unavailable' as const,
      reason: replayDiagnostics.missingClose
        ? 'The backend did not supply enough authoritative candle close times. Update the backend and retry.'
        : 'At least two finalized candles with valid chronological close times are required.' }
    : { kind: 'ready' as const, reason: undefined };

  return {
    history: finalHistory, replayIdentity, replayGate, replayDiagnostics, replayCandles: replayBars.candles, confirmed: confirmed.candles, forming: currentBar,
    feedError: observation.error,
    marketStatus: accepted ? poll?.marketStatus : undefined, clockOffset: accepted ? poll?.clockOffset : undefined,
    timezone: accepted ? poll?.exchangeTimezone : undefined,
    freshness: observation.error || currentLoad?.error ? 'stale'
      : currentBar?.freshness ?? finalHistory?.freshness ?? 'unavailable',
    loading,
    error: currentLoad?.error, retry: () => setRetry(previous => ({ key, attempt: (previous?.attempt ?? 0) + 1 })),
  };
}
