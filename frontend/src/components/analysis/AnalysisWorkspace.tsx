import { IndicatorPill, IndicatorSettingsDialog, useIndicatorPreferences } from './IndicatorSettings';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import type { Candle } from '../../types/api';
import { useSelectedInstrument } from '../../contexts/SelectedInstrumentContext';
import { apiRequest } from '../../services/api';
import { analyticsViewStore } from '../../services/analyticsViewStore';
import { snapshotStore, type PreparedSnapshot } from '../../services/snapshotStore';
import { invalidateSnapshotValidation, isCompleteSnapshot, loadAnalyticsSnapshot, observeSnapshotDataset } from '../../services/analyticsSnapshotLoader';
import { portfolioService } from '../../services/portfolioService';
import { candlePollDelay, createCandlePollController, type PolledCandleState } from '../../services/candlePolling';
import { changeDigits, cn, formatDate, formatDateTime, formatNumber, formatPercent, formatSignedFixed, toneForNumber } from '../../utils/format';
import { pricePrecisionFor, minMoveFromMetadata } from '../../utils/precision';
import { compactTimeframe, defaultDaysFor, intervalLabel, isDefaultInterval, isIntradayInterval } from '../../utils/timeframes';
import { resolvePreviousClose } from '../charts/candleReconcile';
import { Button } from '../common/Button';
import { Icon } from '../common/Icon';
import { EmptyState, ErrorState, LoadingPanel, Notice } from '../common/States';
import { PriceChart } from '../charts/PriceChart';
import { PriceRangeDashboard, type RangeLevel } from './PriceRangeDashboard';
import { isDatasetIdentity, samePolicy } from '../../services/datasetIdentity';
import { ProvisionalRating } from './ProvisionalRating';
import type { OverlayToggles } from '../charts/PriceChart';
import { TechnicalGauge } from './TechnicalGauge';
import { TechnicalTable } from './TechnicalTable';
import { TimeframeSelector } from './TimeframeSelector';
import { AddIntervalPopover } from '../charts/AddIntervalPopover';

const OPTIONAL_INTERVALS = 'tradely.optional-intervals';
const NO_CANDLES: Candle[] = [];

function saveOptionalIntervals(intervals: string[]): void {
  try {
    localStorage.setItem(OPTIONAL_INTERVALS, JSON.stringify(intervals));
  } catch { /* The preference remains available for this session. */ }
}

function savedOptionalIntervals(): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(OPTIONAL_INTERVALS) ?? '[]');
    return Array.isArray(value) ? value.filter((id): id is string => typeof id === 'string' && !isDefaultInterval(id)) : [];
  } catch {
    return [];
  }
}

function technicalRefreshInterval(interval: string): number {
  switch (interval) {
    case '1m': return 20_000;
    case '3m': return 30_000;
    case '5m': return 45_000;
    case '15m':
    case '30m': return 60_000;
    case '45m':
    case '1h': return 2 * 60_000;
    case '2h':
    case '4h':
    case '6h':
    case '8h':
    case '12h': return 5 * 60_000;
    case '1d':
    case '3d': return 15 * 60_000;
    case '1wk':
    case '1w': return 30 * 60_000;
    case '1mo':
    case '1M': return 60 * 60_000;
    default: return 5 * 60_000;
  }
}

function ToggleChip({
  active,
  disabled,
  onClick,
  children,
}: {
  active: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      disabled={disabled}
      className={cn(
        'rounded border px-1.5 py-0.5 text-2xs font-medium transition-colors',
        active
          ? 'border-terminal-accent/60 bg-terminal-accentSoft text-terminal-accent'
          : 'border-terminal-border text-terminal-muted hover:text-terminal-text',
      )}
    >
      {children}
    </button>
  );
}

export function AnalysisWorkspace({
  watchlistExpanded,
  onToggleWatchlist,
}: {
  watchlistExpanded: boolean;
  onToggleWatchlist: () => void;
}) {
  const [searchParams, setSearchParams] = useSearchParams();
  const selected = useSelectedInstrument();

  const { symbol, name, market, exchange, interval, days, instrumentId } = selected;
  const [optionalIntervals, setOptionalIntervals] = useState(savedOptionalIntervals);
  const defaults = selected.timeframes.filter(({ id }) => isDefaultInterval(id));
  const selectedExtras = selected.timeframes.filter(({ id }) => !isDefaultInterval(id)
    && (optionalIntervals.includes(id) || interval === id));
  const availableExtras = selected.timeframes.filter(({ id }) => !isDefaultInterval(id)
    && !selectedExtras.some((extra) => extra.id === id));

  const indicator = useIndicatorPreferences();
  const [settings, setSettings] = useState<{ kind: 'smc' | 'mlma'; open: boolean } | null>(null);
  const openSettings = (kind: 'smc' | 'mlma') => setSettings({ kind, open: true });
  const closeSettings = () => setSettings((previous) => previous && { ...previous, open: false });
  const saved = indicator.data?.values;
  const previous = analyticsViewStore.get();
  const overlays: OverlayToggles = saved ? {
    sma: saved.legacy.sma === true, ema: saved.legacy.ema === true, bollinger: saved.legacy.bollinger === true,
  } : previous.overlays;
  const showRsi = saved ? saved.legacy.rsi === true : previous.showRsi;
  const showMacd = saved ? saved.legacy.macd === true : previous.showMacd;
  const [rangeOverlay, setRangeOverlay] = useState<{ identity: string; levels: RangeLevel[] } | null>(null);
  const updateRangeLevels = useCallback((levels: RangeLevel[]) => {
    if (instrumentId) setRangeOverlay({ identity: instrumentId, levels });
  }, [instrumentId]);
  const [polledState, setPolledState] = useState<PolledCandleState | null>(null);
  const [displayed, setDisplayed] = useState<{ instrumentId: string; interval: string; snapshot: PreparedSnapshot }>();
  const [refresh, setRefresh] = useState<{ key: string; busy: boolean; error: string | null }>();
  const [loadAttempt, setLoadAttempt] = useState(0);
  const forceNextLoadRef = useRef<string | null>(null);
  const [loadState, setLoadState] = useState<{
    key: string;
    status: 'loading' | 'ready' | 'error';
    error?: string;
  } | null>(null);
  const [watchState, setWatchState] = useState<{
    instrumentId: string;
    loading: boolean;
    message: string | null;
    error: string | null;
  }>();

  useEffect(() => {
    if (instrumentId) {
      analyticsViewStore.setSelection({ instrumentId, interval, days });
    }
  }, [instrumentId, interval, days]);

  // Technical ratings and indicators refresh at a slower, timeframe-aware
  // cadence from the newest provider-confirmed candle; the chart's forming
  // OHLCV is polled independently below.
  useEffect(() => {
    if (!instrumentId) return undefined;
    const refreshIfVisible = () => {
      if (!document.hidden) setLoadAttempt((value) => value + 1);
    };
    const timer = window.setInterval(
      refreshIfVisible,
      technicalRefreshInterval(interval),
    );
    document.addEventListener('visibilitychange', refreshIfVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', refreshIfVisible);
    };
  }, [instrumentId, interval]);

  const snapshotKey = instrumentId ? `${instrumentId}\u0000${interval}` : '';
  const requestedRef = useRef(snapshotKey);
  requestedRef.current = snapshotKey;
  const refreshing = refresh?.key === snapshotKey && refresh.busy;
  const refreshError = refresh?.key === snapshotKey ? refresh.error : null;
  const watchFeedback = watchState?.instrumentId === instrumentId ? watchState : null;
  const displayedChart = displayed?.instrumentId === instrumentId ? displayed : undefined;
  const displayedInterval = displayedChart?.interval ?? interval;
  const candleKey = `${instrumentId}\u0000${displayedInterval}`;
  const activePolledState = polledState?.key === candleKey ? polledState : null;
  const snapshot = displayedChart?.snapshot;
  const polledIdentity = activePolledState?.datasetIdentity;
  const snapshotIdentity = snapshot?.provenance;
  const basisMismatch = isDatasetIdentity(polledIdentity) && isDatasetIdentity(snapshotIdentity)
    && (!samePolicy(snapshotIdentity, polledIdentity)
      || polledIdentity.action_basis_revision > snapshotIdentity.action_basis_revision
      || (polledIdentity.action_basis_revision === snapshotIdentity.action_basis_revision
        && polledIdentity.price_basis_status === 'pending'));
  const usableSnapshot = !basisMismatch && isCompleteSnapshot(snapshot) ? snapshot : undefined;
  const transitioning = Boolean(displayedChart && displayedInterval !== interval);
  const snapshotLoading = loadState?.key === snapshotKey && loadState.status === 'loading';
  const snapshotError = loadState?.key === snapshotKey && loadState.status === 'error'
    ? loadState.error ?? 'Analytics could not be loaded.'
    : null;
  const snapshotStale = Boolean(usableSnapshot && (
    usableSnapshot.analysis?.is_stale === true
    || usableSnapshot.technical_ratings?.is_stale === true
    || usableSnapshot.provenance?.data_freshness === 'stale'
  ));
  const data = usableSnapshot?.analysis ?? null;
  const visibleWarnings = data?.warnings.filter(
    (warning: string) => !warning.toLowerCase().startsWith('latest candle is stale for this market'),
  ) ?? [];
  const technicals = usableSnapshot?.technical_ratings ?? null;
  const indicatorSeries = usableSnapshot?.indicator_series ?? null;
  const currency = selected.currency || (market === 'india' ? 'INR' : market === 'crypto' ? 'USDT' : 'USD');
  const quote = selected.quote;
  const oldPolledBasis = usableSnapshot && isDatasetIdentity(polledIdentity) && isDatasetIdentity(snapshotIdentity)
    && (!samePolicy(polledIdentity, snapshotIdentity)
      || polledIdentity.action_basis_revision !== snapshotIdentity.action_basis_revision);
  const snapshotForming = usableSnapshot?.forming_candle;
  const activeFormingCandle = oldPolledBasis ? null : activePolledState
    ? activePolledState.formingCandle
    : Date.parse(snapshotForming?.expected_close_at ?? '') > Date.now() ? snapshotForming : null;
  const activePolledCandles = useMemo(
    () => oldPolledBasis ? NO_CANDLES : activePolledState?.candles ?? NO_CANDLES,
    [activePolledState, oldPolledBasis],
  );
  const activePollSequence = activePolledState?.sequence ?? 0;
  const activeLiveQuote = quote && !quote.isStale ? quote : null;
  const intraday = isIntradayInterval(displayedInterval);
  const manifest = instrumentId ? snapshotStore.getManifestItem(instrumentId, interval) : undefined;
  const updating = refreshing || (snapshotLoading && Boolean(usableSnapshot));
  const error = manifest?.last_error ?? null;

  useEffect(() => {
    if (!basisMismatch) return;
    snapshotStore.invalidateSnapshot(instrumentId, displayedInterval);
    invalidateSnapshotValidation(instrumentId, displayedInterval);
    setDisplayed(undefined);
    if (displayedInterval === interval) setLoadAttempt((value) => value + 1);
  }, [basisMismatch, instrumentId, interval, displayedInterval]);

  // Provider candle data supplies the authoritative open, accumulated high/low,
  // close, and cumulative volume. One adaptive poll feeds both the confirmed
  // tail and the forming bar through the reconciler; it is aborted on any
  // instrument/timeframe change and never starts a second loop.
  useEffect(() => {
    if (!instrumentId || !symbol || !exchange) return undefined;
    const key = `${instrumentId}\u0000${displayedInterval}`;
    const viewer = crypto.randomUUID();
    const controller = createCandlePollController({
      key,
      intervalMs: () => candlePollDelay(market, displayedInterval),
      shouldPoll: () => !document.hidden && navigator.onLine,
      fetch: (signal) => apiRequest('/api/market/live-candle', {
        query: { instrument_id: instrumentId, interval: displayedInterval, viewer }, signal, timeoutMs: 8_000,
      }),
      onUpdate: (state) => {
        if (isDatasetIdentity(state.datasetIdentity)) observeSnapshotDataset(instrumentId, displayedInterval, state.datasetIdentity);
        setPolledState(state);
      },
      onContractMismatch: (message) => {
        if (import.meta.env.DEV) {
          console.warn(`[candle-poll] ${key}: ${message}`);
        }
      },
      // A failed poll keeps the last valid state; the chart never blanks.
      onError: () => undefined,
    });
    controller.start();
    const onVisibilityChange = () => {
      if (!document.hidden) void controller.pollOnce();
    };
    window.addEventListener('online', onVisibilityChange);
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      window.removeEventListener('online', onVisibilityChange);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      controller.stop();
      void apiRequest('/api/market/live-subscription', { method: 'DELETE', query: { viewer }, timeoutMs: 3_000 })
        .catch(() => undefined);
    };
  }, [instrumentId, symbol, market, exchange, displayedInterval]);

  useEffect(() => {
    if (!instrumentId) return undefined;
    const identity = instrumentId;
    const timeframe = interval;
    const key = `${identity}\u0000${timeframe}`;
    const controller = new AbortController();
    let active = true;
    const forceRefresh = forceNextLoadRef.current === key;
    if (forceRefresh) forceNextLoadRef.current = null;
    function commit(snapshot: PreparedSnapshot) {
      if (!active || requestedRef.current !== key) return;
      snapshotStore.setSnapshot(identity, timeframe, snapshot);
      setDisplayed((previous) => previous?.snapshot === snapshot ? previous : { instrumentId: identity, interval: timeframe, snapshot });
    }
    async function load(): Promise<void> {
      setLoadState({ key, status: 'loading' });
      try {
        const payload = await loadAnalyticsSnapshot(identity, timeframe, {
          signal: controller.signal,
          forceRefresh,
          refreshLatest: forceRefresh,
          reuseRecentlyValidated: true,
          onCached: commit,
        });
        if (!active || requestedRef.current !== key) return;
        commit(payload);
        setLoadState({ key, status: 'ready' });
      } catch (caught) {
        if (!active || controller.signal.aborted || requestedRef.current !== key) return;
        setLoadState({
          key,
          status: 'error',
          error: caught instanceof Error ? caught.message : 'Analytics could not be loaded.',
        });
      }
    }

    void load();
    return () => {
      active = false;
      controller.abort();
    };
  }, [instrumentId, interval, loadAttempt]);

  const latestPolledCandle = activePolledCandles.length
    ? activePolledCandles[activePolledCandles.length - 1]
    : null;
  const last = activeLiveQuote?.last
    ?? activeFormingCandle?.close
    ?? latestPolledCandle?.close
    ?? data?.latest.close
    ?? null;
  const priceMetadata =
    data?.price_metadata
    ?? technicals?.price_metadata
    ?? indicatorSeries?.price_metadata
    ?? selected.instrument
    ?? null;
  const pricePrecision = pricePrecisionFor(last, priceMetadata);
  const priceMinMove = minMoveFromMetadata(priceMetadata);
  // While a forming bar is active the latest completed close is the prior
  // close; without one it is the bar before the latest completed candle.
  const previousClose = useMemo(() => resolvePreviousClose({
    snapshotCandles: data?.candles ?? NO_CANDLES,
    polledCandles: activePolledCandles,
    formingCandle: activeFormingCandle,
    interval: displayedInterval,
    market,
    now: Math.floor(Date.now() / 1000),
  }), [data?.candles, activePolledCandles, activeFormingCandle, displayedInterval, market]);
  const change =
    activeLiveQuote?.change ??
    quote?.change ??
    (last !== null && previousClose !== null ? last - previousClose : null);
  const changePct =
    activeLiveQuote?.changePct ??
    quote?.changePct ??
    (change !== null && previousClose ? (change / previousClose) * 100 : null);
  const changeTone = toneForNumber(change);

  function changeTimeframe(nextInterval: string) {
    const next = new URLSearchParams(searchParams);
    next.set('interval', nextInterval);
    next.set('days', String(defaultDaysFor(nextInterval)));
    setSearchParams(next, { replace: true });
  }

  async function refreshAll() {
    if (!instrumentId || refreshing) return;
    setRefresh({ key: snapshotKey, busy: true, error: null });
    selected.reload();
    try {
      await apiRequest('/api/analytics/precompute/refresh', {
        method: 'POST', query: { instrument_id: instrumentId, interval },
      });
      // A deliberate refresh must ignore both the navigation validation window
      // and any cached local bundle, then replace the chart in place.
      invalidateSnapshotValidation(instrumentId, interval);
      if (requestedRef.current === snapshotKey) {
        forceNextLoadRef.current = snapshotKey;
        setLoadAttempt((value) => value + 1);
      }
      setRefresh((state) => state?.key === snapshotKey ? { ...state, busy: false } : state);
    } catch (caught) {
      const error = caught instanceof Error ? caught.message : 'Refresh failed.';
      setRefresh((state) => state?.key === snapshotKey ? { ...state, busy: false, error } : state);
    }
  }

  async function addToWatchlist() {
    if (!instrumentId) {
      return;
    }
    setWatchState({ instrumentId, loading: true, message: null, error: null });
    try {
      await portfolioService.addWatchlist({ instrument_id: instrumentId });
      setWatchState((state) => state?.instrumentId === instrumentId
        ? { ...state, loading: false, message: `${symbol} Added to Watchlist` } : state);
    } catch (caught) {
      const error = caught instanceof Error ? caught.message : 'Could Not Add Instrument';
      setWatchState((state) => state?.instrumentId === instrumentId ? { ...state, loading: false, error } : state);
    }
  }

  return (
    <div className="tv-technicals space-y-3">
      {instrumentId ? (
        <>
        <div className="tv-instrument-heading flex min-w-0 flex-wrap items-start justify-between gap-x-4 gap-y-2">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <h1 className="text-lg font-semibold leading-none tracking-tight text-terminal-text">
                  {symbol}
                </h1>
                <span className="truncate text-xs text-terminal-muted">{name}</span>
              </div>
              <div className="tv-quote-readout mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <span className="num text-xl font-semibold leading-none text-terminal-text">
                  {formatNumber(last, pricePrecision)}
                  <span className="ml-1 text-2xs font-normal text-terminal-muted">{currency}</span>
                </span>
                <span
                  className={cn(
                    'num text-xs font-medium',
                    changeTone === 'positive'
                      ? 'text-terminal-green'
                      : changeTone === 'negative'
                        ? 'text-terminal-red'
                        : 'text-terminal-muted',
                  )}
                >
                  {change === null ? '—' : formatSignedFixed(change, changeDigits(change, pricePrecision))}
                  {'  '}
                  {formatPercent(changePct, 2, true)}
                </span>
                <span className="text-2xs text-terminal-muted">
                  {intervalLabel(displayedInterval)} · As of {formatDateTime(activeLiveQuote?.last != null ? activeLiveQuote.asOf : activeFormingCandle?.provider_observation_at ?? latestPolledCandle?.timestamp ?? data?.as_of)}
                </span>
              </div>
            </div>

            <div className="ml-auto flex shrink-0 items-center gap-1.5">
              <button
                type="button"
                aria-label={watchlistExpanded ? 'Collapse watchlist' : 'Expand watchlist'}
                aria-expanded={watchlistExpanded}
                aria-controls="analytics-watchlist"
                onClick={onToggleWatchlist}
                className="hidden items-center gap-1 rounded border border-terminal-border px-2 py-1 text-2xs text-terminal-muted hover:bg-terminal-hover hover:text-terminal-text xl:inline-flex"
              >
                <Icon name={watchlistExpanded ? 'chevronRight' : 'chevronLeft'} size={12} />
                Watchlist
              </button>
              {watchFeedback?.message ? (
                <span role="status" className="mr-1 text-2xs text-terminal-green">{watchFeedback.message}</span>
              ) : null}
              {watchFeedback?.error ? (
                <span role="alert" className="mr-1 text-2xs text-terminal-red">{watchFeedback.error}</span>
              ) : null}
              <Button size="sm" icon="refresh" onClick={() => void refreshAll()} loading={refreshing}>
                Refresh
              </Button>
              <Button
                size="sm"
                variant="primary"
                icon="plus"
                loading={watchFeedback?.loading}
                disabled={!instrumentId}
                onClick={addToWatchlist}
              >
                Watchlist
              </Button>
            </div>

            <div className="flex min-w-0 basis-full items-center gap-2" aria-label="Chart timeframe controls">
              <div className="min-w-0 flex-1 overflow-x-auto p-0.5">
                <div className="flex w-max items-center gap-1">
                <TimeframeSelector
                  className="tv-timeframe-selector w-max"
                  options={[...defaults, ...selectedExtras]}
                  value={interval}
                  onChange={changeTimeframe}
                />
                <AddIntervalPopover market={market} options={availableExtras} onAdd={(id) => {
                  const next = Array.from(new Set([...optionalIntervals, id]));
                  setOptionalIntervals(next);
                  saveOptionalIntervals(next);
                  changeTimeframe(id);
                }} />
                {selectedExtras.map(({ id }) => <button type="button" key={id}
                  className="comparison-overlay whitespace-nowrap"
                  aria-label={`Remove ${intervalLabel(id)} interval`}
                  onClick={() => {
                    const next = optionalIntervals.filter((item) => item !== id);
                    setOptionalIntervals(next);
                    saveOptionalIntervals(next);
                    if (interval === id) changeTimeframe('1d');
                  }}>× {compactTimeframe(id)}</button>)}
                </div>
              </div>
              <span className="tv-chart-state num" role="status"
                tabIndex={0} data-tooltip={snapshotError ?? manifest?.last_error ?? ''}>
                {snapshotStale ? 'Stale' : updating ? 'Updating' : data?.history_truncated ? 'Partial history'
                  : data && snapshotError ? 'Cached' : data ? 'Ready' : manifest?.status === 'FAILED' ? 'Unavailable' : 'Preparing'}
              </span>
            </div>
          </div>

          {snapshotError && usableSnapshot && <div role="status" className="text-xs text-terminal-muted">
            {snapshotError} <button type="button" className="underline" onClick={() => setLoadAttempt((value) => value + 1)}>Retry</button>
          </div>}
          {refreshError && <Notice tone="negative">{refreshError}</Notice>}
          {visibleWarnings.map((warning: string) => <Notice key={warning} tone="warning">{warning}</Notice>)}
        </>
      ) : null}

          <section className="panel-surface tv-price-chart">
            <PriceChart
              chartSummary={data ? `${intervalLabel(displayedInterval)} · ${data.candles.length} Bars` : ''}
              pendingLabel={transitioning && !snapshotError ? `Preparing ${intervalLabel(interval)}…` : undefined}
              placeholder={data ? undefined : !instrumentId && !selected.loading ? (
                <EmptyState title="No Instrument Selected" description={selected.error ?? "Search for a ticker, pair, or asset."}
                  icon="search" />
              ) : snapshotError || manifest?.status === 'FAILED' ? (
                <ErrorState title="Analytics Unavailable" message={snapshotError ?? error ?? 'Chart data is unavailable.'}
                  onRetry={() => setLoadAttempt((value) => value + 1)} />
              ) : <LoadingPanel label={symbol ? `Loading ${symbol} · ${intervalLabel(interval)}` : 'Loading Analytics'} rows={4} />}
              controls={<>
                {(['smc', 'mlma'] as const).map(kind => <IndicatorPill
                  key={kind} kind={kind} active={saved?.[kind].enabled !== false}
                  disabled={!saved || (indicator.busy && !settings?.open)}
                  onToggle={() => void indicator.save(kind, { enabled: saved?.[kind].enabled === false })}
                  onSettings={() => openSettings(kind)} />)}
                <ToggleChip
                  disabled={!saved || indicator.busy}
                  active={overlays.sma}
                  onClick={() => saved && !indicator.busy && void indicator.save('legacy', { sma: !overlays.sma })}
                >
                  SMA
                </ToggleChip>
                <ToggleChip
                  disabled={!saved || indicator.busy}
                  active={overlays.ema}
                  onClick={() => saved && !indicator.busy && void indicator.save('legacy', { ema: !overlays.ema })}
                >
                  EMA
                </ToggleChip>
                <ToggleChip
                  disabled={!saved || indicator.busy}
                  active={overlays.bollinger}
                  onClick={() =>
                    saved && !indicator.busy && void indicator.save('legacy', { bollinger: !overlays.bollinger })
                  }
                >
                  Bollinger
                </ToggleChip>
                <ToggleChip disabled={!saved || indicator.busy} active={showRsi} onClick={() => saved && !indicator.busy && void indicator.save('legacy', { rsi: !showRsi })}>
                  RSI
                </ToggleChip>
                <ToggleChip disabled={!saved || indicator.busy} active={showMacd} onClick={() => saved && !indicator.busy && void indicator.save('legacy', { macd: !showMacd })}>
                  MACD
                </ToggleChip>
              </>}
              notice={indicator.error && !settings?.open && <p role="alert" className="px-2 py-1 text-xs text-terminal-red">
                {indicator.error} {!saved && <button type="button" className="underline" onClick={indicator.retry}>Retry settings</button>}
              </p>}
              candles={data?.candles ?? NO_CANDLES}
              rangeLevels={data && rangeOverlay?.identity === instrumentId ? rangeOverlay.levels : undefined}
              clockOffset={activePolledState?.clockOffset}
              marketStatus={activePolledState?.marketStatus}
              series={indicatorSeries?.series ?? null}
              overlays={overlays}
              advancedIndicators={saved ? { smc: saved.smc, mlma: saved.mlma } : undefined}
              showRsi={showRsi}
              showMacd={showMacd}
              instrumentId={instrumentId}
              timeframe={displayedInterval}
              datasetScope={JSON.stringify([snapshotIdentity?.provider_id, snapshotIdentity?.provider_symbol,
                snapshotIdentity?.adjustment_mode, snapshotIdentity?.session_policy, snapshotIdentity?.aggregation_version,
                snapshotIdentity?.action_basis_revision, snapshotIdentity?.price_basis_status])}
              symbol={symbol}
              pricePrecision={pricePrecision}
              priceMinMove={priceMinMove}
              intraday={intraday}
              formingCandle={activeFormingCandle}
              polledCandles={activePolledCandles}
              pollSequence={activePollSequence}
              market={market}
              livePrice={activeLiveQuote?.last ?? activeFormingCandle?.close ?? null}
              height={480}
            />
            {settings && saved && indicator.data && <IndicatorSettingsDialog key={settings.kind} kind={settings.kind}
              open={settings.open} values={saved[settings.kind]} fields={indicator.data.fields[settings.kind]} error={indicator.error}
              busy={indicator.busy} save={indicator.save} onClose={closeSettings} />}
          </section>

      {instrumentId ? (
        <PriceRangeDashboard key={instrumentId} instrumentId={instrumentId} market={market} currency={currency}
          digits={pricePrecision} onLevels={updateRangeLevels} quote={activeLiveQuote} />
      ) : null}

      {instrumentId && <>
          <section className="tv-rating-overview">
            <header className="tv-rating-overview-header">
              <div>
                <h2 className="tv-rating-overview-title">Technical Analysis</h2>

              </div>
              {data && <span
                className="tv-rating-overview-asof"
                tabIndex={0} data-tooltip={`Latest completed candle: ${formatDate(technicals?.as_of ?? data.as_of)}`}
              >
                Updated {formatDate(technicals?.calculation_timestamp ?? usableSnapshot?.generated_at ?? data.as_of)}
              </span>}
            </header>
            <div className="tv-rating-gauges">
              {technicals ? (
                <>
                  <TechnicalGauge label="Oscillators" summary={technicals.summary.oscillators} />
                  <TechnicalGauge label="Overview" summary={technicals.summary.overall} size="hero" />
                  <TechnicalGauge label="Moving Averages" summary={technicals.summary.moving_averages} />
                </>
              ) : error ? (
                <ErrorState message={error} onRetry={() => void refreshAll()} />
              ) : (
                <LoadingPanel label="Loading technical ratings" rows={3} />
              )}
            </div>
            {data && <ProvisionalRating instrumentId={instrumentId} interval={displayedInterval} />}
          </section>

          {technicals ? (
            <div className="tv-technical-tables grid grid-cols-1 gap-3 xl:grid-cols-2">
              <TechnicalTable
                title="Moving Averages"
                rows={technicals.moving_averages}
                summary={technicals.summary.moving_averages}
              />
              <TechnicalTable
                title="Oscillators"
                rows={technicals.oscillators}
                summary={technicals.summary.oscillators}
              />
            </div>
          ) : !snapshotError ? (
            <div className="tv-technical-tables grid grid-cols-1 gap-3 xl:grid-cols-2">
              <section className="tv-technical-table" aria-label="Moving averages">
                <h2 className="tv-technical-table-title">Moving Averages</h2>
                <LoadingPanel label="Loading moving averages" rows={15} className="tv-technical-loading" />
              </section>
              <section className="tv-technical-table" aria-label="Oscillators">
                <h2 className="tv-technical-table-title">Oscillators</h2>
                <LoadingPanel label="Loading oscillators" rows={11} className="tv-technical-loading" />
              </section>
            </div>
          ) : null}

      </>}
    </div>
  );
}
