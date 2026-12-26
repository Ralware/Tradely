import { useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from 'react';
import type { CSSProperties, PointerEvent } from 'react';
import { useNavigate, useOutletContext } from 'react-router-dom';
import { useSelectedInstrument } from '../contexts/SelectedInstrumentContext';
import { useChartCandles } from '../hooks/useChartCandles';
import { useResearchIndicators } from '../hooks/useResearchIndicators';
import { useIndicatorCatalog } from '../hooks/useIndicatorCatalog';
import { useIndicatorComparison } from '../hooks/useIndicatorComparison';
import { ResearchChart, type ResearchChartControls, type ResearchSource } from '../components/charts/ResearchChart';
import { ResearchIndicatorSettings } from '../components/charts/ResearchIndicatorSettings';
import { parseTimestampToEpochSeconds } from '../components/charts/liveCandleUtils';
import { reconcileCandles, type ReconciledCandle } from '../components/charts/candleReconcile';
import { CHART_DISPLAY_TYPES, type ChartDisplayType } from '../components/charts/chartDisplay';
import type { DrawingSurface } from '../components/charts/drawing/DrawingPrimitive';
import { DrawingPanels, DrawingRail } from '../components/charts/drawing/DrawingTools';
import { PriceAlertSettings, StudySettings } from '../components/charts/drawing/StudySettings';
import { drawingBasis } from '../components/charts/drawing/drawingStore';
import { useChartDrawings } from '../components/charts/drawing/useChartDrawings';
import { useChartStudies } from '../components/charts/drawing/useChartStudies';
import { usePriceAlerts } from '../components/charts/drawing/usePriceAlerts';
import { InstrumentHeader } from '../components/instruments/SymbolSelector';
import { type ChartShellControls } from '../components/layout/AppShell';
import { MobileNavigationButton } from '../components/layout/WorkspaceHeader';
import { Button } from '../components/common/Button';
import { DateTimeField } from '../components/common/DateTimeField';
import { Select } from '../components/common/Select';
import { Dialog } from '../components/common/Dialog';
import { Icon, type IconName } from '../components/common/Icon';
import { AnalysisWatchlist } from '../components/analysis/AnalysisWatchlist';
import type { WatchlistItem } from '../types/api';
import { compactTimeframe, defaultDaysFor, tvInterval } from '../utils/timeframes';
import { instrumentPath } from '../utils/navigation';
import { marketService } from '../services/marketService';
import { isDatasetIdentity, samePriceBasis } from '../services/datasetIdentity';
import { freezeTimeline, initialReplay, isReplaySession, replayReducer, replaySpeeds, type ReplaySpeed, type Timeline } from '../services/replayEngine';
import { readSuperView, saveSuperView } from '../services/superViewStore';
import { exchangeClock } from '../indicators/periods';
import '../styles/superview.css';

const day = 86_400_000;
const ranges = [['1D', 1], ['5D', 5], ['1M', 30], ['3M', 90], ['6M', 180], ['1Y', 365], ['5Y', 1825], ['All', 0]] as const;
/** TradingView shows these intervals as one-click pills; the rest stay in the dropdown. */
const TIMEFRAME_PILLS = ['1m', '15m', '1h', '2h', '4h', '1d', '1wk', '1mo'];
const empty: ReconciledCandle[] = [];
const SV_WATCHLIST_PREF = 'tradely.superview.watchlist';
const SV_WATCHLIST_WIDTH_PREF = 'tradely.superview.watchlist.width';
const SV_DEFAULT_WIDTH = 280;
const SV_MIN_WIDTH = 224;
const SV_MAX_WIDTH = 420;
const clampWatchlistWidth = (value: number) => Math.min(SV_MAX_WIDTH, Math.max(SV_MIN_WIDTH, Math.round(value)));
function readWatchlistExpanded(): boolean {
  try { return localStorage.getItem(SV_WATCHLIST_PREF) !== 'collapsed'; } catch { return true; }
}
function readWatchlistWidth(): number {
  try {
    const saved = Number(localStorage.getItem(SV_WATCHLIST_WIDTH_PREF));
    return Number.isFinite(saved) && saved > 0 ? clampWatchlistWidth(saved) : SV_DEFAULT_WIDTH;
  } catch { return SV_DEFAULT_WIDTH; }
}

export function SuperViewPage() {
  const selected = useSelectedInstrument();
  const { instrument, instrumentId, interval, market } = selected;
  const shell = useOutletContext<ChartShellControls>();
  const navigate = useNavigate();
  const controls = useRef<ResearchChartControls>(null);
  const [replay, dispatch] = useReducer(replayReducer, initialReplay);
  const [replayScope, setReplayScope] = useState('');
  const [replayDrawingId, setReplayDrawingId] = useState<string>();
  const [sessionInterval, setSessionInterval] = useState('');
  const [replayTimezone, setReplayTimezone] = useState('UTC');
  const [history, setHistory] = useState<{ key: string; days: number }>();
  const [modal, setModal] = useState<'indicators' | 'chart' | 'date' | 'studies' | 'alerts' | null>(null);
  const [drawingSurface, setDrawingSurface] = useState<DrawingSurface | null>(null);
  const [confirmSymbol, setConfirmSymbol] = useState<string>();
  const [date, setDate] = useState('');
  const [message, setMessage] = useState<string>();
  const [following, setFollowing] = useState(true);
  const [switching, setSwitching] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [preferences, setPreferences] = useState(readSuperView);
  const [desktop, setDesktop] = useState(() => typeof window === 'undefined' || window.matchMedia('(min-width: 1280px)').matches);
  const [watchlistOpen, setWatchlistOpen] = useState(readWatchlistExpanded);
  const [watchlistDrawer, setWatchlistDrawer] = useState<'unused' | 'open' | 'closed'>('unused');
  const [watchlistWidth, setWatchlistWidth] = useState(readWatchlistWidth);
  const watchlistRailRef = useRef<HTMLElement>(null);
  const watchlistDrag = useRef<{ startX: number; startWidth: number; width: number; frame: number | null } | null>(null);

  useEffect(() => {
    const media = window.matchMedia('(min-width: 1280px)');
    const update = () => {
      setDesktop(media.matches);
      if (media.matches) setWatchlistDrawer(state => state === 'open' ? 'closed' : state);
    };
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);

  function toggleWatchlist() {
    if (!desktop) {
      setWatchlistDrawer(state => state === 'open' ? 'closed' : 'open');
      return;
    }
    const next = !watchlistOpen;
    setWatchlistOpen(next);
    try { localStorage.setItem(SV_WATCHLIST_PREF, next ? 'expanded' : 'collapsed'); } catch { /* ignore */ }
  }

  function saveWatchlistWidth(next: number) {
    const value = clampWatchlistWidth(next);
    setWatchlistWidth(value);
    watchlistRailRef.current?.style.setProperty('--watchlist-width', `${value}px`);
    try { localStorage.setItem(SV_WATCHLIST_WIDTH_PREF, String(value)); } catch { /* ignore */ }
  }

  function beginWatchlistResize(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || watchlistDrag.current || !watchlistRailRef.current) return;
    event.currentTarget.focus({ preventScroll: true });
    event.currentTarget.setPointerCapture(event.pointerId);
    const startWidth = watchlistRailRef.current.getBoundingClientRect().width;
    watchlistDrag.current = { startX: event.clientX, startWidth, width: startWidth, frame: null };
    watchlistRailRef.current.dataset.resizing = 'true';
    event.preventDefault();
  }

  function resizeWatchlist(event: PointerEvent<HTMLDivElement>) {
    const active = watchlistDrag.current;
    if (!active) return;
    active.width = clampWatchlistWidth(active.startWidth + active.startX - event.clientX);
    if (active.frame !== null) return;
    active.frame = requestAnimationFrame(() => {
      active.frame = null;
      watchlistRailRef.current?.style.setProperty('--watchlist-width', `${active.width}px`);
    });
  }

  function endWatchlistResize() {
    const active = watchlistDrag.current;
    if (!active) return;
    if (active.frame !== null) cancelAnimationFrame(active.frame);
    watchlistDrag.current = null;
    saveWatchlistWidth(active.width);
    if (watchlistRailRef.current) delete watchlistRailRef.current.dataset.resizing;
  }

  function handleSelectWatchlistItem(item: WatchlistItem) {
    if (watchlistDrawer === 'open') setWatchlistDrawer('closed');
    const id = item.instrument_id ?? [item.market, item.exchange, item.symbol].join(':');
    navigateSymbol(id);
  }

  const switchRequest = useRef<AbortController | null>(null);
  const frozenFrames = useRef(new Map<string, Timeline>());
  const pendingFrame = useRef<{ interval: string; timeline: Timeline } | null>(null);
  const rangeRequest = useRef<number | null>(null);
  const goToRequest = useRef<number | null>(null);
  const viewKey = instrumentId + '.' + interval;
  const historyDays = history?.key === viewKey ? history.days : defaultDaysFor(interval);
  const session = isReplaySession(replay) && replayScope === instrumentId && sessionInterval === interval ? replay : null;
  const selecting = replay.phase === 'SELECTING_START' && replayScope === instrumentId && sessionInterval === interval;
  const replayRouting = replayScope === instrumentId && pendingFrame.current?.interval === interval;
  const research = useResearchIndicators();
  const supported = instrument?.capabilities?.historical_ohlcv !== false ? instrument : null;
  const live = useChartCandles(supported, interval, historyDays, !session && !selecting && !replayRouting);
  const replayClose = session?.instant;
  const clockZone = preferences.timezone === 'utc' ? 'UTC'
    : session ? replayTimezone : live.timezone ?? exchangeClock(market, selected.exchange).timezone;

  const liveBars = useMemo(() => live.forming ? [...live.confirmed, live.forming] : live.confirmed, [live.confirmed, live.forming]);
  const timeline = session?.timeline;
  const cursor = session?.cursor;
  const revealed = useMemo(() => cursor === undefined ? empty : timeline!.prefix(cursor), [cursor, timeline]);
  const selectingTimeline = selecting && replay.phase === 'SELECTING_START' ? replay.timeline : null;
  // Keep the newest eligible candle hidden during selection so replay always
  // starts with at least one future bar available.
  const selectionBars = useMemo(() => selectingTimeline?.prefix(selectingTimeline.count - 2) ?? empty, [selectingTimeline]);
  const replayActive = Boolean(session);
  const source = useMemo<ResearchSource>(() => replayRouting ? { mode: 'replay', candles: empty } : replayActive
    ? { mode: 'replay', candles: revealed }
    : selecting ? { mode: 'replay', candles: selectionBars }
      : { mode: 'live', candles: liveBars, forming: live.forming, clockOffset: live.clockOffset, marketStatus: live.marketStatus },
  [replayActive, replayRouting, selecting, revealed, selectionBars, liveBars, live.forming, live.clockOffset, live.marketStatus]);
  const catalog = useIndicatorCatalog();
  const comparison = useIndicatorComparison(catalog, {
    instrumentId, currency: instrument?.price_currency ?? instrument?.currency, interval, days: historyDays, mode: source.mode, candles: source.candles,
    replayCeiling: session?.ceiling ?? (selectingTimeline ? selectingTimeline.closeAt(selectingTimeline.count - 1) : undefined),
  });
  const catalogActive = (id: keyof typeof catalog.entries) => catalog.entries[id].enabled && catalog.entries[id].visible;
  const smcActive = catalogActive('superview_smc_v1');
  const squeezeActive = catalogActive('superview_squeeze_v1');
  const smc = useMemo(() => smcActive ? research.values.superview_smc_v1
    : { ...research.values.superview_smc_v1, enabled: false, stEnabled: false }, [research.values.superview_smc_v1, smcActive]);
  const squeeze = useMemo(() => squeezeActive ? research.values.superview_squeeze_v1
    : { ...research.values.superview_squeeze_v1, enabled: false }, [research.values.superview_squeeze_v1, squeezeActive]);
  const basis = drawingBasis(session?.timeline.identity ?? selectingTimeline?.identity ?? live.history?.identity);
  const drawingReplay = source.mode === 'replay' ? replayDrawingId : undefined;
  const drawingScope = useMemo(() => ({ instrumentId, timeframe: interval, basis, replayId: drawingReplay }), [instrumentId, interval, basis, drawingReplay]);
  const drawing = useChartDrawings({ surface: drawingSurface, scope: drawingScope, candles: source.candles,
    selecting: selecting || replayRouting, replayClose });
  const alertObservation = !session && !selecting && live.forming && !['stale', 'reconnecting', 'awaiting_confirmation'].includes(live.freshness)
    ? live.forming : null;
  const alerts = usePriceAlerts({ instrumentId, basis, enabled: source.mode === 'live' && !!supported,
    price: alertObservation?.close, observation: alertObservation?.provider_observation_at ?? alertObservation?.observed_at });
  const showProfile = catalogActive('volumeProfile');
  const showSessions = catalogActive('sessionHighlighting');
  const studies = useChartStudies({ surface: drawingSurface, candles: source.candles, instrumentId, timeframe: interval,
    displayed: drawing.displayed, showProfile, showSessions, alertLines: alerts.lines });
  const chartType = CHART_DISPLAY_TYPES.some(option => option.id === preferences.chartType) ? preferences.chartType : 'candlestick';
  const pillFrames = selected.timeframes.filter(frame => TIMEFRAME_PILLS.includes(frame.id));
  const moreFrames = selected.timeframes.filter(frame => !TIMEFRAME_PILLS.includes(frame.id));

  useEffect(() => {
    if (!import.meta.env.DEV || !instrumentId) return;
    const report = { instrumentId, interval, verifiedIdentity: live.replayIdentity,
      ...live.replayDiagnostics, readiness: live.replayGate.kind, phase: replay.phase, cursor };
    console.debug('[Tradely replay]', report);
  }, [instrumentId, interval, live.replayIdentity, live.replayDiagnostics, live.replayGate.kind, replay.phase, cursor]);

  const resetReplay = useCallback(() => {
    switchRequest.current?.abort();
    pendingFrame.current = null;
    setSwitching(false);
    frozenFrames.current.clear();
    dispatch({ type: 'exit' });
  }, []);

  useLayoutEffect(() => {
    const pending = pendingFrame.current;
    if (pending && pending.interval === interval && replayScope === instrumentId) {
      pendingFrame.current = null;
      setSessionInterval(interval);
      dispatch({ type: 'switch', timeline: pending.timeline });
      setSwitching(false);
      return;
    }
    if (replay.phase !== 'LIVE' && (replayScope !== instrumentId || sessionInterval !== interval)) {
      resetReplay();
    }
  }, [instrumentId, interval, replay.phase, replayScope, sessionInterval, resetReplay]);
  useEffect(() => () => switchRequest.current?.abort(), []);
  useEffect(() => {
    const observe = () => setFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener('fullscreenchange', observe);
    return () => document.removeEventListener('fullscreenchange', observe);
  }, []);
  useEffect(() => {
    if (session?.phase !== 'REPLAY_PLAYING' || switching) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) dispatch({ type: 'tick' });
    }, 1000 / session.speed);
    return () => window.clearInterval(timer);
  }, [session?.phase, session?.speed, switching]);
  const exitReplay = useCallback(() => {
    resetReplay();
    setReplayDrawingId(undefined);
    setMessage(undefined);
  }, [resetReplay]);

  const { focused, setFocused } = shell;
  useEffect(() => {
    function keydown(event: KeyboardEvent) {
      const target = event.target;
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey
        || (target instanceof Element && target.closest('dialog, input, textarea, select, [role=combobox], [contenteditable]'))
        || document.querySelector('dialog[open]')) return;
      if (event.key === 'Escape') {
        if (selecting) exitReplay();
        else if (focused && !document.fullscreenElement) setFocused(false);
        return;
      }
      if (!session || switching) return;
      if (event.code === 'Space' && !(target instanceof Element && target.closest('button, a'))) {
        event.preventDefault();
        dispatch({ type: 'toggle' });
      }
      if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
        event.preventDefault();
        dispatch({ type: 'step', direction: event.key === 'ArrowRight' ? 1 : -1 });
      }
    }
    window.addEventListener('keydown', keydown);
    return () => window.removeEventListener('keydown', keydown);
  }, [session, selecting, focused, setFocused, switching, exitReplay]);

  useEffect(() => {
    if (live.loading || session || selecting) return;
    if (rangeRequest.current !== null) {
      controls.current?.showRange(rangeRequest.current);
      rangeRequest.current = null;
    }
    if (goToRequest.current !== null) {
      if (!controls.current?.goTo(goToRequest.current)) setMessage('That date is outside available history.');
      goToRequest.current = null;
    }
  }, [live.loading, session, selecting]);

  function navigateSymbol(id: string) {
    setModal(null);
    if (id === instrumentId) return;
    if (session || selecting) {
      setConfirmSymbol(id);
      dispatch({ type: 'pause' });
      return;
    }
    setMessage(undefined);
    void navigate(instrumentPath({ instrument_id: id, market }, { workspace: '/superview', interval }));
  }

  function chooseReplay() {
    if (live.replayGate.kind !== 'ready' || !live.replayIdentity) {
      setMessage(live.replayGate.reason ?? 'The backend did not verify the historical dataset identity.');
      return;
    }
    const frozen = freezeTimeline(live.replayCandles, live.replayIdentity, Date.now());
    if (frozen.count < 2) {
      setMessage('At least two completed bars with authoritative close times are required.');
      return;
    }
    frozenFrames.current.set(interval, frozen);
    setReplayDrawingId(crypto.randomUUID());
    setReplayScope(instrumentId);
    setSessionInterval(interval);
    setReplayTimezone(clockZone);
    setMessage(undefined);
    dispatch({ type: 'select', timeline: frozen });
  }

  async function chooseInterval(next: string) {
    if (next === interval || !instrument || switching) return;
    if (selecting) exitReplay();
    setMessage(undefined);
    if (session) {
      dispatch({ type: 'pause' });
      const controller = new AbortController();
      switchRequest.current?.abort();
      switchRequest.current = controller;
      setSwitching(true);
      try {
        let nextTimeline = frozenFrames.current.get(next);
        if (!nextTimeline) {
          const days = Math.min(3650, Math.max(defaultDaysFor(next), Math.ceil((session.ceiling - session.instant) / day) + 5));
          const response = await marketService.getCandles({
            instrumentId, interval: next, days, endAt: new Date(session.ceiling).toISOString(),
            adjustmentMode: session.timeline.identity.adjustment_mode,
          }, controller.signal);
          if (controller.signal.aborted) return;
          const basis = response.dataset_identity;
          if (response.instrument?.instrument_id !== instrumentId || response.interval !== next
            || !isDatasetIdentity(basis) || !samePriceBasis(basis, session.timeline.identity)) {
            throw new Error('The other timeframe has a different price basis. Exit replay to start a new session.');
          }
          const completed = reconcileCandles({ snapshotCandles: response.candles, interval: next, market }).candles;
          nextTimeline = freezeTimeline(completed, basis, session.ceiling);
        }
        if (nextTimeline.indexAt(session.instant) < 0) throw new Error('No completed bars are available at this replay time. Exit replay to start again.');
        frozenFrames.current.set(next, nextTimeline);
        pendingFrame.current = { interval: next, timeline: nextTimeline };
      } catch (error) {
        if (!controller.signal.aborted) setMessage(error instanceof Error ? error.message : 'Timeframe unavailable.');
        return;
      } finally {
        if (switchRequest.current === controller && !pendingFrame.current) setSwitching(false);
      }
    }
    void navigate(instrumentPath(instrument, { workspace: '/superview', interval: next }));
  }

  function expandHistory() {
    if (live.loading || live.error || !live.history || live.history.truncated || session || selecting || historyDays >= 3650) return;
    setHistory({ key: viewKey, days: Math.min(3650, historyDays * 2) });
  }

  function dateDialog() {
    setDate('');
    setMessage(undefined);
    setModal('date');
  }

  function applyDate(event: React.FormEvent) {
    event.preventDefault();
    const dateText = date.trim().replace(' ', 'T');
    const time = parseTimestampToEpochSeconds(dateText + 'Z');
    if (time === null) {
      setMessage('Enter a valid UTC date and time.');
      return;
    }
    if (!controls.current?.goTo(time)) {
      const instant = time * 1000;
      if (session || selecting || instant > Date.now() || (Date.now() - instant) / day > 3650 || live.history?.truncated) {
        setMessage('That date is outside the available chart history.');
        return;
      }
      const requested = Math.min(3650, Math.max(historyDays + 1, Math.ceil((Date.now() - instant) / day) + 7));
      goToRequest.current = time;
      setHistory({ key: viewKey, days: requested });
    }
    setMessage(undefined);
    setModal(null);
  }

  function selectRange(days: number) {
    if (!days) { controls.current?.fit(); return; }
    const last = source.candles.at(-1);
    if (!last) return;
    const since = last.time - days * day / 1000;
    if (!session && !selecting && since < source.candles[0].time && days > historyDays && !live.history?.truncated) {
      rangeRequest.current = since;
      setHistory({ key: viewKey, days });
    } else controls.current?.showRange(since);
  }

  function chartPreference(change: Parameters<typeof saveSuperView>[0]) {
    saveSuperView(change);
    setPreferences(previous => ({ ...previous, ...change }));
  }

  return <section className="superview" aria-label="SuperView">
    <div className="superview-stage">
    <header className="research-toolbar">
      {!shell.focused && <MobileNavigationButton {...shell} />}
      <div className="tv-symbol-group">
        <InstrumentHeader name={selected.name} symbol={selected.symbol} onSelect={item => navigateSymbol(item.instrument_id)} />
      </div>
      <span className="tv-toolbar-divider" aria-hidden="true" />
      <div className="tv-segment" role="group" aria-label="Timeframe">
        {pillFrames.map(frame => <button type="button" key={frame.id} className="tv-segment-item" aria-pressed={frame.id === interval}
          disabled={!supported || switching} onClick={() => void chooseInterval(frame.id)}>{tvInterval(frame.id)}</button>)}
        {moreFrames.length > 0 && <Select aria-label="More timeframes" wrapperClassName="research-timeframe" value={moreFrames.some(frame => frame.id === interval) ? interval : ''}
          disabled={!supported || switching}
          options={[{ value: '', label: '…' }, ...moreFrames.map(frame => ({ value: frame.id, label: compactTimeframe(frame.id) }))]}
          onChange={event => { if (event.target.value) void chooseInterval(event.target.value); }} />}
      </div>
      <span className="tv-toolbar-divider" aria-hidden="true" />
      <Select aria-label="Chart type" wrapperClassName="research-chart-type" menuMinWidth={172} value={chartType ?? 'candlestick'}
        options={CHART_DISPLAY_TYPES.map(({ id, label }) => ({ value: id, label }))}
        onChange={event => chartPreference({ chartType: event.target.value as ChartDisplayType })} />
      <span className="tv-toolbar-divider" aria-hidden="true" />
      <Tool label="Indicators" icon="chart" onClick={() => {
        if (session) dispatch({ type: 'pause' });
        setModal('indicators');
      }} />
      <Tool label="Replay" active={Boolean(selecting || session)} icon="replay" disabled={!session && !selecting && live.replayGate.kind !== 'ready'}
        onClick={() => session || selecting ? exitReplay() : chooseReplay()} />
      <div className="research-actions">
        <span className="tv-toolbar-divider" aria-hidden="true" />
        <Tool label="Drawings" icon="trendingUp" active={drawing.open} onClick={() => {
          if (drawing.open) drawing.choose('crosshair');
          drawing.setOpen(!drawing.open);
        }} />
        <Tool label="Chart settings" icon="settings" onClick={() => setModal('chart')} />
        <Tool label="Watchlist" icon="star" active={desktop ? watchlistOpen : watchlistDrawer === 'open'} onClick={toggleWatchlist} />
        <Tool label={shell.focused ? 'Exit focus mode' : 'Focus mode'} icon="sidebar" active={shell.focused}
          onClick={() => shell.setFocused(!shell.focused)} />
      </div>
    </header>
    <div className="research-main" data-drawing-tools={drawing.open || undefined}>
      <DrawingRail model={drawing} />
      {selected.symbol && <ResearchChart ref={controls} source={source} contextKey={viewKey} viewKey={viewKey + (session ? '.replay' : '')}
        instrument={selected.symbol ? [compactTimeframe(interval), selected.exchange].filter(Boolean).join(' · ') : ''}
        title={selected.name ?? undefined} symbol={selected.symbol ?? undefined}
        timeframe={interval} market={market} exchange={selected.exchange} grid={preferences.grid !== false} timezone={clockZone}
        metadata={session || selecting ? instrument : live.history?.priceMetadata ?? instrument}
        chartType={chartType} onDrawingSurface={setDrawingSurface}
        indicatorOptions={{ entries: catalog.entries, comparison: comparison.values, comparisonStatus: comparison.status }}
        smc={smc} squeeze={squeeze} selecting={selecting} onOlder={expandHistory} onReplayFollow={setFollowing}
        onSelectStart={time => {
          const index = time === null ? -1 : selectingTimeline?.indexOfOpen(time) ?? -1;
          if (index < 0 || index >= selectionBars.length) return;
          setMessage(undefined);
          dispatch({ type: 'start', index });
        }} />}
      {!source.candles.length && <div className="research-empty">
        <div className="research-empty-panel">
          {selected.loading || live.loading ? <strong role="status">Loading chart…</strong>
            : <strong>{selected.symbol ? 'Chart unavailable' : 'Choose a symbol to open SuperView'}</strong>}
          {selected.error || live.error ? <p role="alert">{selected.error ?? live.error}</p>
            : instrument && !supported && <p>This listing has no supported historical candle feed.</p>}
          {live.error && <Button onClick={live.retry}>Retry</Button>}
        </div>
      </div>}
      <DrawingPanels model={drawing} replay={Boolean(session)} />
      {((message && modal !== 'date') || alerts.notice) && <div className="research-messages">
        {message && modal !== 'date' && <div className="research-message" role="status">
          {message}<button type="button" aria-label="Dismiss" onClick={() => setMessage(undefined)}>×</button>
        </div>}
        {alerts.notice && <div className="research-message" role="status">{alerts.notice}
          <button type="button" aria-label="Dismiss price alert" onClick={alerts.dismiss}>×</button>
        </div>}
      </div>}
    </div>
    <footer className="research-footer">
      {selecting ? <div className="research-replay" aria-label="Select replay start">
        <span>Select a closed candle</span>
        <button type="button" onClick={exitReplay}>Cancel</button>
      </div> : session ? <div className="research-replay" aria-label="Replay controls">
        <button type="button" disabled={switching} onClick={() => dispatch({ type: 'restart' })}>Restart</button>
        <button type="button" disabled={switching} aria-label="Previous candle" onClick={() => dispatch({ type: 'step', direction: -1 })}>◀</button>
        <button type="button" disabled={switching || session.phase === 'REPLAY_FINISHED'} onClick={() => dispatch({ type: 'toggle' })}>
          {session.phase === 'REPLAY_PLAYING' ? 'Pause' : 'Play'}
        </button>
        <button type="button" disabled={switching} aria-label="Next candle" onClick={() => dispatch({ type: 'step', direction: 1 })}>▶</button>
        <Select aria-label="Playback speed" wrapperClassName="research-speed" value={String(session.speed)}
          options={replaySpeeds.map(speed => ({ value: String(speed), label: String(speed) + '\u00d7' }))}
          onChange={event => dispatch({ type: 'speed', speed: Number(event.target.value) as ReplaySpeed })} />
        {!following && <button type="button" onClick={() => controls.current?.followReplay()}>Follow cursor</button>}
        <output className="num">{replayClose && new Intl.DateTimeFormat(undefined, { timeZone: clockZone, dateStyle: 'medium', timeStyle: 'short' }).format(replayClose)}</output>
        {session.phase === 'REPLAY_FINISHED' && <span role="status">End of data</span>}
        {switching && <span role="status">Checking timeframe…</span>}
        <button type="button" onClick={exitReplay}>Exit replay</button>
      </div> : <div className="research-ranges" aria-label="Chart date ranges">
        {ranges.map(([title, days]) => <button type="button" key={title} onClick={() => selectRange(days)} disabled={!source.candles.length}>{title}</button>)}
      </div>}
      {!selecting && !session && live.replayGate.kind === 'preparing' && <span role="status">{live.replayGate.reason}</span>}
      {!selecting && !session && live.replayGate.kind === 'unavailable' && supported && <div className="research-unavailable">
        <span role="status">{live.replayGate.reason}</span>
        <button type="button" onClick={() => { setMessage(undefined); live.retry(); }}>Retry replay history</button>
      </div>}
      <span className="research-spacer" />
      <div className="research-footer-tools">
        {!selecting && <button type="button" onClick={dateDialog} disabled={!source.candles.length}>Go to date</button>}
        {!selecting && <button type="button" onClick={() => controls.current?.fit()} disabled={!source.candles.length}>Fit</button>}
        <span>{clockZone}</span>
        <ZoneClock zone={clockZone} />
        {!session && !selecting && supported && <span className="research-freshness" tabIndex={0}>
          {live.marketStatus === 'closed' ? 'Market closed' : live.freshness.replaceAll('_', ' ')}
        </span>}
      </div>
    </footer>
    </div>
    <aside id="superview-watchlist" ref={watchlistRailRef} aria-label="SuperView watchlist"
      className="tv-watchlist-rail" data-expanded={watchlistOpen} inert={!watchlistOpen}
      style={{ '--watchlist-width': `${watchlistWidth}px` } as CSSProperties}>
      {desktop && <>
        <div className="tv-watchlist-divider" role="separator" aria-label="Resize SuperView watchlist"
          aria-orientation="vertical" aria-controls="superview-watchlist-panel" aria-valuemin={SV_MIN_WIDTH}
          aria-valuemax={SV_MAX_WIDTH} aria-valuenow={watchlistWidth} aria-valuetext={`${watchlistWidth} pixels`}
          tabIndex={watchlistOpen ? 0 : -1}
          onPointerDown={beginWatchlistResize} onPointerMove={resizeWatchlist} onLostPointerCapture={endWatchlistResize}
          onPointerUp={endWatchlistResize} onPointerCancel={endWatchlistResize}
          onKeyDown={event => {
            const sizes: Record<string, number> = {
              ArrowLeft: watchlistWidth + 12, ArrowRight: watchlistWidth - 12, Home: SV_MIN_WIDTH, End: SV_MAX_WIDTH,
            };
            const next = sizes[event.key];
            if (next === undefined) return;
            event.preventDefault();
            saveWatchlistWidth(next);
          }} />
        <div className="tv-watchlist-panel" id="superview-watchlist-panel">
          <AnalysisWatchlist selectedInstrumentId={selected.instrumentId} onSelectInstrument={handleSelectWatchlistItem} onCollapse={toggleWatchlist} />
        </div>
      </>}
    </aside>
    <Dialog title="Watchlist" hiddenTitle open={!desktop && watchlistDrawer === 'open'}
      initialFocus=".analytics-watchlist-close" onClose={() => setWatchlistDrawer('closed')}
      className="tv-analysis-watchlist-drawer">
      {!desktop && watchlistDrawer !== 'unused' && (
        <AnalysisWatchlist selectedInstrumentId={selected.instrumentId}
          onSelectInstrument={handleSelectWatchlistItem} onClose={() => setWatchlistDrawer('closed')} />
      )}
    </Dialog>
    {modal === 'indicators' && <ResearchIndicatorSettings model={research} catalog={catalog} onClose={() => setModal(null)} />}
    {modal === 'studies' && <StudySettings studies={studies} showProfile={showProfile} showSessions={showSessions}
      onFixedRange={drawing.canEdit ? () => {
        drawing.setOpen(true);
        drawing.setShow(true);
        drawing.choose('fixedProfile');
        setModal(null);
      } : undefined}
      onProfile={enabled => catalog.setEnabled('volumeProfile', enabled)} onSessions={enabled => catalog.setEnabled('sessionHighlighting', enabled)}
      onClose={() => setModal(null)} />}
    {modal === 'alerts' && <PriceAlertSettings model={alerts} price={source.mode === 'live' ? source.candles.at(-1)?.close : undefined}
      onClose={() => setModal(null)} />}
    {modal === 'chart' && <Dialog title="Chart settings" onClose={() => setModal(null)}>
      <div className="research-chart-settings">
        <label><input type="checkbox" checked={preferences.grid !== false}
          onChange={event => chartPreference({ grid: event.target.checked })} /> Grid lines</label>
        <Select label="Display timezone" value={preferences.timezone ?? 'exchange'}
          options={[{ value: 'exchange', label: 'Exchange' }, { value: 'utc', label: 'UTC' }]}
          onChange={event => chartPreference({ timezone: event.target.value === 'utc' ? 'utc' : 'exchange' })} />
        <Button type="button" onClick={() => setModal('studies')}>Chart studies</Button>
        <Button type="button" onClick={() => setModal('alerts')}>Price alerts</Button>
        <Button type="button" onClick={() => {
          const request = fullscreen ? document.exitFullscreen() : document.documentElement.requestFullscreen();
          void request.then(() => setModal(null)).catch(() => { setMessage('Fullscreen is unavailable in this browser.'); setModal(null); });
        }}>{fullscreen ? 'Exit fullscreen' : 'Enter fullscreen'}</Button>
        <Button type="button" onClick={() => setModal(null)}>Done</Button>
      </div>
    </Dialog>}
    {modal === 'date' && <Dialog title="Go to date" onClose={() => setModal(null)}>
      <form className="research-chart-settings" onSubmit={applyDate}>
        <DateTimeField value={date} onChange={setDate} />
        {message && <p role="alert">{message}</p>}
        <Button variant="primary" type="submit">Go to date</Button>
        <Button type="button" onClick={() => setModal(null)}>Cancel</Button>
      </form>
    </Dialog>}
    {confirmSymbol && <Dialog title="Exit replay and switch symbol?" onClose={() => setConfirmSymbol(undefined)}>
      <div className="research-settings-actions">
        <Button onClick={() => setConfirmSymbol(undefined)}>Keep replay</Button>
        <Button variant="primary" onClick={() => {
          const id = confirmSymbol;
          setConfirmSymbol(undefined);
          exitReplay();
          void navigate(instrumentPath({ instrument_id: id, market }, { workspace: '/superview', interval }));
        }}>Exit and switch</Button>
      </div>
    </Dialog>}
  </section>;
}

/** TradingView shows the current exchange/UTC clock in the bottom-right corner. */
function ZoneClock({ zone }: { zone: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  let text: string;
  try {
    text = new Intl.DateTimeFormat('en-GB', { timeZone: zone, hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' }).format(now);
  } catch {
    return null;
  }
  return <span className="tv-clock" aria-label={'Current time in ' + zone}>{text}</span>;
}

function Tool({ label, icon, active, disabled, onClick }: {
  label: string; icon: IconName; active?: boolean; disabled?: boolean; onClick: () => void;
}) {
  return <button type="button" className="research-tool" aria-label={label} aria-pressed={active}
    disabled={disabled} onClick={onClick}><Icon name={icon} size={15} /><span>{label}</span></button>;
}
