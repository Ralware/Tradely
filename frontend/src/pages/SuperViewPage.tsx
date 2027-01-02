import { ThemedSelect } from '../components/common/ThemedSelect';
import { NewsMarkers } from '../components/charts/NewsMarkers';
import { CalendarRss, ChevronDown, Download, Ellipsis, X, StepBack, StepForward, Play, Pause } from 'lucide-react';
import { StockNewsPreview } from '../components/analysis/StockNewsPreview';
import { Link, useLocation } from 'react-router-dom';
import { settings as screenSettings, visibleSettings } from '../screener/snapshot';
import { history as screenHistory } from '../screener/scan';
import { workspaces } from '../components/layout/workspaces';
import { ChartIcon, type ChartAction } from '../components/charts/ChartIcon';
import '../styles/watchlist.css';
import '../styles/superview.css';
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
import { SymbolSelector } from '../components/instruments/SymbolSelector';
import { type ChartShellControls } from '../components/layout/AppShell';
import { AnchoredPopover } from '../components/common/AnchoredPopover';
import { Button } from '../components/common/Button';
import { EmptyState } from '../components/common/States';
import { DateTimeField } from '../components/common/DateTimeField';
import { Select } from '../components/common/Select';
import { Dialog, DialogLayer } from '../components/common/Dialog';
import { WatchlistSidebar } from '../components/watchlist/WatchlistSidebar';
import { MarketStatus, marketState } from '../components/common/MarketStatus';
import type { WatchlistItem } from '../types/api';
import { compactTimeframe, defaultDaysFor, tvInterval } from '../utils/timeframes';
import { instrumentPath } from '../utils/navigation';
import { marketService } from '../services/marketService';
import { isDatasetIdentity, samePriceBasis, samePolicy } from '../services/datasetIdentity';
import { freezeTimeline, initialReplay, isReplaySession, replayReducer, replaySpeeds, type ReplaySpeed, type Timeline } from '../services/replayEngine';
import { readSuperView, saveSuperView } from '../services/superViewStore';
import { exchangeClock } from '../indicators/periods';

const day = 86_400_000;
const ranges = [['1D', 1], ['5D', 5], ['1M', 30], ['3M', 90], ['6M', 180], ['YTD', -1], ['1Y', 365], ['5Y', 1825], ['All', 3650]] as const;
/** TradingView shows these intervals as one-click pills; the rest stay in the dropdown. */
const PRIMARY_INTERVALS = ['1m', '15m', '1h', '2h', '4h', '1d', '1wk', '1mo'];
const empty: ReconciledCandle[] = [];
const SV_WATCHLIST_PREF = 'tradely.superview.watchlist';
const SV_WATCHLIST_WIDTH_PREF = 'tradely.superview.watchlist.width';
const SV_DEFAULT_WIDTH = 380;
const SV_MIN_WIDTH = 310;
const SV_MAX_WIDTH = 420;
const clampWatchlistWidth = (value: number) => Math.min(SV_MAX_WIDTH, Math.max(SV_MIN_WIDTH, Math.round(value)));
function readWatchlistExpanded(): boolean {
  try { return localStorage.getItem(SV_WATCHLIST_PREF) === 'expanded'; } catch { return false; }
}
function readWatchlistWidth(): number {
  try {
    const saved = Number(localStorage.getItem(SV_WATCHLIST_WIDTH_PREF));
    return Number.isFinite(saved) && saved> 0 ? clampWatchlistWidth(saved) : SV_DEFAULT_WIDTH;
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
  const [range, setRange] = useState<{ key: string; days: number }>();
  const [fullscreen, setFullscreen] = useState(false);
  const [preferences, setPreferences] = useState(readSuperView);
  const [shortFooter, setShortFooter] = useState(() => window.matchMedia('(max-width: 639px)').matches);
  const [compact, setCompact] = useState(() => window.matchMedia('(max-width: 1023px)').matches);
  const [desktop, setDesktop] = useState(() => typeof window === 'undefined' || window.matchMedia('(min-width: 1280px)').matches);
  const [eventsOpen, setEventsOpen] = useState(false);
  const [eventCategory, setEventCategory] = useState('');
  const [eventRelevance, setEventRelevance] = useState('');
  const [newsOptionsOpen, setNewsOptionsOpen] = useState(false);
  const newsOptions = useRef<HTMLButtonElement>(null);
  const newsToggle = useRef<HTMLButtonElement>(null);
  const [newsOpen, setNewsOpen] = useState(false);
  const [watchlistOpen, setWatchlistOpen] = useState(readWatchlistExpanded);
  const [watchlistDrawer, setWatchlistDrawer] = useState<'unused' | 'open' | 'closed'>('unused');
  const [watchlistWidth, setWatchlistWidth] = useState(readWatchlistWidth);
  const watchlistRailRef = useRef<HTMLElement>(null);
  const watchlistDrag = useRef<{ startX: number; startWidth: number; width: number; frame: number | null } | null>(null);

  useEffect(() => {
    const small = window.matchMedia('(max-width: 639px)');
    const narrow = window.matchMedia('(max-width: 1023px)');
    const media = window.matchMedia('(min-width: 1280px)');
    const update = () => {
      setShortFooter(small.matches);
      setCompact(narrow.matches);
      setNewsOptionsOpen(false);
      setDesktop(media.matches);
      if (media.matches) setWatchlistDrawer(state => state === 'open' ? 'closed' : state);
    };
    update();
    media.addEventListener('change', update);
    small.addEventListener('change', update);
    narrow.addEventListener('change', update);
    return () => {
      small.removeEventListener('change', update);
      narrow.removeEventListener('change', update);
      media.removeEventListener('change', update);
    };
  }, []);

  function toggleWatchlist() {
    if (newsOpen) {
      setNewsOpen(false);
      if (desktop && watchlistOpen) return;
    }
    if (!desktop) {
      setWatchlistDrawer(state => state === 'open' ? 'closed' : 'open');
      return;
    }
    const next = !watchlistOpen;
    setWatchlistOpen(next);
    try { localStorage.setItem(SV_WATCHLIST_PREF, next ? 'expanded' : 'collapsed'); } catch { /* ignore */ }
  }

  function setWatchlistTrackWidth(width: number) {
    const style = watchlistRailRef.current?.closest<HTMLElement>('.superview')?.style;
    style?.setProperty('--sv-side-track', `${width + 4}px`);
    style?.setProperty('--sv-panel-width', `${width}px`);
  }

  function saveWatchlistWidth(next: number) {
    const value = clampWatchlistWidth(next);
    setWatchlistWidth(value);
    setWatchlistTrackWidth(value);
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
      setWatchlistTrackWidth(active.width);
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
  const rangeRequest = useRef<{ key: string; since: number } | null>(null);
  const goToRequest = useRef<number | null>(null);
  const viewKey = instrumentId + '.' + interval;
  const historyDays = history?.key === viewKey ? history.days : defaultDaysFor(interval);
  const session = isReplaySession(replay) && replayScope === instrumentId && sessionInterval === interval ? replay : null;
  const selecting = replay.phase === 'SELECTING_START' && replayScope === instrumentId && sessionInterval === interval;
  const replayRouting = replayScope === instrumentId && pendingFrame.current?.interval === interval;
  const research = useResearchIndicators();
  const { state } = useLocation();
  const [dismissed, dismissScreen] = useState(false);
  const screen = useMemo(() => {
    const request = state?.screen;
    if (dismissed || !request || request.instrumentId !== instrumentId || request.interval !== interval) return;
    try {
      const config = visibleSettings(screenSettings(request.config));
      const cutoff = Number.isFinite(request.cutoff) ? Number(request.cutoff) : undefined;
      const time = Number.isFinite(request.time) ? Number(request.time) : undefined;
      const first = Number.isFinite(request.firstTime) ? Number(request.firstTime) : undefined;
      const last = Number.isFinite(request.lastTime) ? Number(request.lastTime) : undefined;
      const count = Number.isSafeInteger(request.count) ? Number(request.count) : undefined;
      const identity = isDatasetIdentity(request.identity) ? request.identity : undefined;
      const days = Number.isSafeInteger(request.days) && request.days >= 1 && request.days <= 3650
        ? Number(request.days) : defaultDaysFor(interval);
      return { config, cutoff, time, first, last, count, identity, days };
    } catch { return; }
  }, [dismissed, state, instrumentId, interval]);
  const supported = instrument?.capabilities?.historical_ohlcv !== false ? instrument : null;
  const live = useChartCandles(supported, interval, historyDays, !session && !selecting && !replayRouting);
  const footerStatus = marketState({ market: live.marketStatus, failed: live.feedError,
    freshness: live.freshness, pending: !live.forming && (live.loading || live.freshness === 'live') });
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
      : { mode: 'live', candles: liveBars, forming: live.forming, freshness: live.feedError ? 'disconnected' : live.freshness, clockOffset: live.clockOffset, marketStatus: live.marketStatus },
  [replayActive, replayRouting, selecting, revealed, selectionBars, liveBars, live.forming, live.feedError, live.freshness, live.clockOffset, live.marketStatus]);
  const catalog = useIndicatorCatalog();
  const comparison = useIndicatorComparison(catalog, {
    instrumentId, currency: instrument?.price_currency ?? instrument?.currency, interval, days: historyDays, mode: source.mode, candles: source.candles,
    replayCeiling: session?.ceiling ?? (selectingTimeline ? selectingTimeline.closeAt(selectingTimeline.count - 1) : undefined),
  });
  const indicatorOptions = useMemo(() => ({ entries: catalog.entries, comparison: comparison.values,
    comparisonStatus: comparison.status }), [catalog.entries, comparison.values, comparison.status]);
  const onSelectStart = useCallback((time: number | null) => {
    const index = time === null ? -1 : selectingTimeline?.indexOfOpen(time) ?? -1;
    if (index < 0 || index >= selectionBars.length) return;
    setMessage(undefined);
    dispatch({ type: 'start', index });
  }, [selectionBars, selectingTimeline]);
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
  const primaryFrames = compact ? [] : selected.timeframes.filter(frame => PRIMARY_INTERVALS.includes(frame.id));
  const moreFrames = compact ? selected.timeframes : selected.timeframes.filter(frame => !PRIMARY_INTERVALS.includes(frame.id));

  useEffect(() => {
    if (!import.meta.env.DEV || !instrumentId) return;
    const report = { instrumentId, interval, verifiedIdentity: live.replayIdentity,
      ...live.replayDiagnostics, readiness: live.replayGate.kind, phase: replay.phase, cursor };
    console.debug('[Tradely replay]', report);
  }, [instrumentId, interval, live.replayIdentity, live.replayDiagnostics, live.replayGate.kind, replay.phase, cursor]);

  const appliedScreen = useRef<typeof screen>(undefined);
  useEffect(() => {
    if (!instrument || !screen || appliedScreen.current === screen) return;
    if (!screen.cutoff) {
      if (live.loading || !live.confirmed.length) return;
      appliedScreen.current = screen;
      goToRequest.current = screen.time ?? null;
      setMessage('Developing screen · Live candles can change after the scan.');
      return;
    }
    const cutoff = screen.cutoff;
    const controller = new AbortController();
    setMessage('Loading screen replay…');
    void marketService.getCandles({ instrumentId, interval, days: screen.days,
      endAt: new Date(cutoff).toISOString() }, controller.signal).then(response => {
      if (controller.signal.aborted) return;
      if (!isDatasetIdentity(response.dataset_identity)) throw Error();
      if (screen.identity && (!samePriceBasis(screen.identity, response.dataset_identity)
        || !samePolicy(screen.identity, response.dataset_identity))) throw Error();
      const bars = screenHistory(response, instrument, interval, cutoff)
        .filter(bar => (screen.first == null || bar.time >= screen.first) && (screen.last == null || bar.time <= screen.last));
      if (screen.count != null && (bars.length !== screen.count || bars[0]?.time !== screen.first
        || bars.at(-1)?.time !== screen.last)) throw Error();
      const frozen = freezeTimeline(bars, response.dataset_identity, cutoff);
      if (!frozen.count || frozen.omitted) throw Error();
      appliedScreen.current = screen;
      frozenFrames.current.set(interval, frozen);
      goToRequest.current = screen.time ?? null;
      setReplayDrawingId(crypto.randomUUID());
      setReplayScope(instrumentId);
      setSessionInterval(interval);
      setReplayTimezone(clockZone);
      setMessage(screen.identity && screen.identity.dataset_revision !== response.dataset_identity.dataset_revision
        ? 'The provider dataset has changed since this scan. Readings may differ.' : undefined);
      dispatch({ type: 'select', timeline: frozen });
      dispatch({ type: 'start', index: frozen.count - 1 });
    }).catch(() => {
      if (!controller.signal.aborted) setMessage('Screen history unavailable or changed. Showing the live chart.');
    });
    return () => controller.abort();
  }, [screen, instrument, instrumentId, interval, clockZone, live.loading, live.confirmed.length]);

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
        if (newsOpen && !selecting && !session) {
          setNewsOpen(false);
          newsToggle.current?.focus();
        } else if (selecting) exitReplay();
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
  }, [session, selecting, focused, setFocused, switching, exitReplay, newsOpen]);

  useEffect(() => {
    if ((live.loading && !session) || (session && !screen) || selecting) return;
    if (rangeRequest.current !== null) {
      if (rangeRequest.current.key === viewKey) controls.current?.showRange(rangeRequest.current.since);
      rangeRequest.current = null;
    }
    if (goToRequest.current !== null) {
      if (!controls.current?.goTo(goToRequest.current)) setMessage('That date is outside available history.');
      goToRequest.current = null;
    }
  }, [live.loading, session, selecting, viewKey, screen, live.confirmed.length]);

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

  const expandHistory = useCallback(() => {
    if (live.loading || live.error || !live.history || live.history.truncated || session || selecting || historyDays >= 3650) return;
    setHistory({ key: viewKey, days: Math.min(3650, historyDays * 2) });
  }, [historyDays, live.error, live.history, live.loading, selecting, session, viewKey]);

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
      if (session || selecting || instant> Date.now() || (Date.now() - instant) / day> 3650 || live.history?.truncated) {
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
    rangeRequest.current = null;
    setRange({ key: viewKey, days });
    const last = source.candles.at(-1);
    if (!last) return;
    const since = days === -1 ? Date.UTC(new Date().getUTCFullYear(), 0, 1) / 1000
      : days === 3650 ? 0 : last.time - days * day / 1000;
    if (days === -1) days = Math.ceil((Date.now() - since * 1000) / day) + 1;
    if (!session && !selecting && since < source.candles[0].time && days> historyDays && !live.history?.truncated) {
      rangeRequest.current = { key: viewKey, since };
      setHistory({ key: viewKey, days });
    } else controls.current?.showRange(since);
  }

  function chartPreference(change: Parameters<typeof saveSuperView>[0]) {
    saveSuperView(change);
    setPreferences(previous => ({ ...previous, ...change }));
  }

  function toggleFullscreen() {
    const request = fullscreen ? document.exitFullscreen() : document.documentElement.requestFullscreen();
    void request.catch(() => setMessage('Fullscreen is unavailable in this browser.'));
  }

  const showNews = newsOpen && source.mode === 'live' && Boolean(instrument);
  const newsTools = <div className="sv-news-tools" role="group" aria-label="Chart news">
    <button type="button" ref={newsToggle} aria-label="Instrument news" title="Instrument news"
      aria-expanded={showNews} aria-controls={instrument && source.mode === 'live' ? 'sv-headlines' : undefined}
      disabled={!instrument || source.mode === 'replay'} onClick={() => setNewsOpen(open => !open)}>
      <ChartIcon name="Instrument news" /><span>News</span>
    </button>
    <button type="button" ref={newsOptions} aria-label="News options" title="News options"
      aria-expanded={newsOptionsOpen} aria-controls="sv-event-filters" disabled={!instrument}
      data-events={eventsOpen} onClick={() => setNewsOptionsOpen(open => !open)}>
      <ChevronDown aria-hidden="true" />
    </button>
    <AnchoredPopover id="sv-event-filters" role="group" aria-label="News display" open={newsOptionsOpen}
      anchorRef={newsOptions} align={compact ? 'end' : 'center'} width={232} gap={6} initialFocus="button"
      onDismiss={() => setNewsOptionsOpen(false)}
      onKeyDown={e => {
        if (e.key === 'Escape') {
          e.preventDefault();
          e.stopPropagation();
          setNewsOptionsOpen(false);
          newsOptions.current?.focus();
        }
      }}>
      <button type="button" aria-pressed={eventsOpen} onClick={() => setEventsOpen(open => !open)}>
        <CalendarRss aria-hidden="true" /> News Events <span aria-hidden="true" />
      </button>
      {eventsOpen && <>
        <label>Event category
          <ThemedSelect aria-label="Marker category" value={eventCategory} onChange={e => setEventCategory(e.target.value)}>
            <option value="">All events</option>{['Crypto', 'Equity', 'Macro'].map(c => <option key={c}>{c}</option>)}
          </ThemedSelect>
        </label>
        <label>Minimum relevance
          <ThemedSelect aria-label="Marker relevance" value={eventRelevance} onChange={e => setEventRelevance(e.target.value)}>
            <option value="">All relevance</option><option value="60">60+</option><option value="80">80+</option>
          </ThemedSelect>
        </label>
        <small>Up to 100 nearby events. Zoom in to narrow the range.</small>
      </>}
    </AnchoredPopover>
  </div>;

  const sideTrack = desktop && showNews ? 384 : desktop && watchlistOpen && !focused ? watchlistWidth + 4 : 0;
  return <section className="superview" aria-label="SuperView"
    style={{ '--sv-side-track': `${sideTrack}px`, '--sv-panel-width': `${watchlistWidth}px` } as CSSProperties}>
    <header className="sv-top">
      <button popoverTarget="workspace-links" aria-label="Workspaces" title="Workspaces"><ChartIcon name="Workspaces" /></button>
      <nav id="workspace-links" popover="auto" aria-label="Workspaces">
        {workspaces.filter(item => item.to !== '/superview').map(item => <Link key={item.to} to={item.to}><item.icon aria-hidden="true" />{item.label}</Link>)}
        <a href="/preferences.html"><Download aria-hidden="true" />Browser backup</a>
      </nav>
      <div className="sv-symbol">
        <ChartIcon name="Search" />
        <SymbolSelector symbol={selected.symbol} onSelect={item => navigateSymbol(item.instrument_id)} />
      </div>
      <div role="group" aria-label="Timeframe">
        {primaryFrames.map(frame => <button type="button" key={frame.id} aria-pressed={frame.id === interval}
          disabled={!supported || switching} onClick={() => void chooseInterval(frame.id)}>{tvInterval(frame.id).replace('H', 'h')}</button>)}
        {moreFrames.length> 0 && <Select aria-label="More timeframes" value={moreFrames.some(frame => frame.id === interval) ? interval : ''}
          disabled={!supported || switching}
          options={[{ value: '', label: 'More timeframes' }, ...moreFrames.map(frame => ({ value: frame.id, label: compactTimeframe(frame.id) }))]}
          onChange={event => { if (event.target.value) void chooseInterval(event.target.value); }} />}
      </div>
      <div className="sv-type" title="Chart type">
        <ChartIcon name="Chart type" />
        <Select aria-label="Chart type" value={chartType ?? 'candlestick'}
        options={CHART_DISPLAY_TYPES.map(({ id, label }) => ({ value: id, label }))}
        onChange={event => chartPreference({ chartType: event.target.value as ChartDisplayType })} />
      </div>
      {compact && newsTools}
      {compact && <button className="icon-button" aria-label="Chart tools" popoverTarget="chart-tools"><Ellipsis aria-hidden="true" /></button>}
      <div id="chart-tools" popover={compact ? 'auto' : undefined} onClick={event => {
        if (compact && (event.target as Element).closest('button')) event.currentTarget.hidePopover();
      }}>
        <Tool label="Indicators" onClick={() => {
          if (session) dispatch({ type: 'pause' });
          if (screen) {
            research.applyPresetForSession(screen.config);
            dismissScreen(true);
          }
          setModal('indicators');
        }} />
        <Tool label="Alert" onClick={() => setModal('alerts')} />
        <Tool label="Replay" active={Boolean(selecting || session)} disabled={!session && !selecting && live.replayGate.kind !== 'ready'}
          onClick={() => session || selecting ? exitReplay() : chooseReplay()} />
        {!compact && newsTools}
        <div className="sv-history">
          <Tool label="Undo drawing" disabled={!drawing.canEdit || !drawing.canUndo} onClick={() => drawing.moveHistory('undo')} />
          <Tool label="Redo drawing" disabled={!drawing.canEdit || !drawing.canRedo} onClick={() => drawing.moveHistory('redo')} />
        </div>
        <div className="sv-actions">
          {!focused && <Tool label="Drawings" active={drawing.open} onClick={() => {
            if (drawing.open) drawing.choose('crosshair');
            drawing.setOpen(!drawing.open);
          }} />}
          <Tool label="Chart settings" onClick={() => setModal('chart')} />
          <Tool label={focused ? 'Exit focus mode' : 'Focus mode'} active={focused} onClick={() => setFocused(!focused)} />
          {document.fullscreenEnabled && <Tool label={fullscreen ? 'Exit fullscreen' : 'Fullscreen'} onClick={toggleFullscreen} />}
        </div>
      </div>
    </header>
    {!focused && <DrawingRail model={drawing} />}
    <div className="chart-stage" onWheel={() => setRange(undefined)} onPointerDown={() => setRange(undefined)}>
      {selected.symbol && <ResearchChart ref={controls} source={source}
        liveHistory={source.mode === 'live' && live.history?.identity ? live.history.candles : undefined}
        contextKey={viewKey} viewKey={viewKey + (session ? '.replay' : '')}
        instrument={selected.symbol ? [compactTimeframe(interval), selected.exchange].filter(Boolean).join(' · ') : ''}
        title={selected.name ?? undefined} symbol={selected.symbol ?? undefined}
        timeframe={interval} market={market} exchange={selected.exchange} grid={preferences.grid !== false} timezone={clockZone}
        metadata={session || selecting ? instrument : live.history?.priceMetadata ?? instrument}
        chartType={chartType} onDrawingSurface={setDrawingSurface}
        indicatorOptions={indicatorOptions}
        smc={screen?.config.superview_smc_v1 ?? smc} squeeze={screen?.config.superview_squeeze_v1 ?? squeeze} selecting={selecting} onOlder={expandHistory} onReplayFollow={setFollowing}
        onSelectStart={onSelectStart} />}
      {eventsOpen && instrument && drawingSurface && !replayRouting && !selecting && !switching &&
        <NewsMarkers category={eventCategory} relevance={eventRelevance} key={viewKey} surface={drawingSurface} candles={source.candles}
          instrumentId={instrument.instrument_id} asOf={replayClose == null ? undefined : replayClose/1000} />}
      {!session && !selecting && (selected.loading || live.loading) &&
        <span className="chart-progress" role="status" aria-label="Loading chart data" />}
      {!selected.symbol && !selected.loading && !selected.error ? (
        <EmptyState title="Choose a symbol to open SuperView"
          description="Search by ticker or name to open a chart, apply indicators, and replay historical candles."
          action={<SymbolSelector label="Search instruments" onSelect={item => navigateSymbol(item.instrument_id)} />} />
      ) : !source.candles.length && <div>
        <div>
          {selected.loading || live.loading ? <strong role="status">Loading chart…</strong>
            : <strong>Chart unavailable</strong>}
          {selected.error || live.error ? <p role="alert">{selected.error ?? live.error}</p>
            : instrument && !supported && <p>This listing has no supported historical candle feed.</p>}
          {live.error && <Button onClick={live.retry}>Retry</Button>}
        </div>
      </div>}
      <DrawingPanels model={drawing} replay={Boolean(session)} />
      {((message && modal !== 'date') || alerts.notice) && <div className="chart-notices">
        {message && modal !== 'date' && <div role="status">
          {message}<button className="icon-button" type="button" aria-label="Dismiss" onClick={() => setMessage(undefined)}><X aria-hidden="true" /></button>
        </div>}
        {alerts.notice && <div role="status">{alerts.notice}
          <button className="icon-button" type="button" aria-label="Dismiss price alert" onClick={alerts.dismiss}><X aria-hidden="true" /></button>
        </div>}
      </div>}
    </div>
    <footer>
      {selecting ? <div aria-label="Select replay start">
        <span>Select a closed candle</span>
        <button type="button" onClick={exitReplay}>Cancel</button>
      </div> : session ? <div aria-label="Replay controls">
        <button type="button" disabled={switching} onClick={() => dispatch({ type: 'restart' })}>Restart</button>
        <button className="icon-button" type="button" disabled={switching} aria-label="Previous candle" onClick={() => dispatch({ type: 'step', direction: -1 })}><StepBack aria-hidden="true" /></button>
        <button type="button" disabled={switching || session.phase === 'REPLAY_FINISHED'} onClick={() => dispatch({ type: 'toggle' })}>
          {session.phase === 'REPLAY_PLAYING' ? <><Pause aria-hidden="true" />Pause</> : <><Play aria-hidden="true" />Play</>}
        </button>
        <button className="icon-button" type="button" disabled={switching} aria-label="Next candle" onClick={() => dispatch({ type: 'step', direction: 1 })}><StepForward aria-hidden="true" /></button>
        <Select aria-label="Playback speed" value={String(session.speed)}
          options={replaySpeeds.map(speed => ({ value: String(speed), label: String(speed) + '\u00d7' }))}
          onChange={event => dispatch({ type: 'speed', speed: Number(event.target.value) as ReplaySpeed })} />
        {!following && <button type="button" onClick={() => controls.current?.followReplay()}>Follow cursor</button>}
        <output>{replayClose && new Intl.DateTimeFormat(undefined, { timeZone: clockZone, dateStyle: 'medium', timeStyle: 'short' }).format(replayClose)}</output>
        {session.phase === 'REPLAY_FINISHED' && <span role="status">End of data</span>}
        {switching && <span role="status">Checking timeframe…</span>}
        <button type="button" onClick={exitReplay}>Exit replay</button>
      </div> : shortFooter ? (
        <Select aria-label="Chart date range" value={range?.key === viewKey ? String(range.days) : ''}
          disabled={!source.candles.length} options={[{ value: '', label: 'Range', disabled: true },
            ...ranges.map(([label, days]) => ({ label, value: String(days) }))]}
          onChange={event => selectRange(Number(event.target.value))} />
      ) : <div aria-label="Chart date ranges">
        {ranges.map(([title, days]) => <button type="button" key={title} aria-pressed={range?.key === viewKey && range.days === days} onClick={() => selectRange(days)} disabled={!source.candles.length}>{title}</button>)}
      </div>}
      {!selecting && !session && live.replayGate.kind === 'preparing' && <span role="status">{live.replayGate.reason}</span>}
      {!selecting && !session && live.replayGate.kind === 'unavailable' && supported && <div>
        <span role="status">{live.replayGate.reason}</span>
        <button type="button" onClick={() => { setMessage(undefined); live.retry(); }}>Retry replay history</button>
      </div>}
      <div className="sv-clock">
        {!selecting && <button type="button" aria-label="Go to date" title="Go to date" onClick={dateDialog} disabled={!source.candles.length}><ChartIcon name="Go to date" /></button>}
        {!selecting && <button type="button" aria-label="Fit" title="Fit" onClick={() => { rangeRequest.current = null; setRange(undefined); controls.current?.fit(); }} disabled={!source.candles.length}><ChartIcon name="Fit" /></button>}
        <ZoneClock zone={clockZone} />
        <span className="sv-zone" title={clockZone}>{clockZone}</span>
        {!session && !selecting && supported && <MarketStatus state={footerStatus} />}
      </div>
    </footer>
    {!focused && <nav className="sv-utilities" aria-label="Chart utilities">
        <Tool label="Watchlist" active={desktop ? watchlistOpen && !showNews : watchlistDrawer === 'open'} onClick={toggleWatchlist} />
        <Tool label="Manage drawings" onClick={() => drawing.setReview(true)} />
    </nav>}
    {instrument && source.mode==='live' && <section id="sv-headlines" className="sv-news" aria-label="Instrument headlines" hidden={!showNews}>
      <StockNewsPreview key={instrument.instrument_id} instrument={instrument} visible={showNews}
        onClose={() => { setNewsOpen(false); newsToggle.current?.focus(); }} />
    </section>}
    <aside id="superview-watchlist" ref={watchlistRailRef} aria-label="SuperView watchlist"
       data-expanded={desktop && watchlistOpen && !focused && !showNews}
       hidden={!desktop || showNews} inert={!watchlistOpen || focused || showNews}>
      {desktop && <>
        <div role="separator" aria-label="Resize SuperView watchlist"
          hidden={!watchlistOpen || focused || showNews} aria-orientation="vertical" aria-controls="superview-watchlist-panel" aria-valuemin={SV_MIN_WIDTH}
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
        <div id="superview-watchlist-panel">
          <WatchlistSidebar selectedInstrumentId={selected.instrumentId} onSelectInstrument={handleSelectWatchlistItem} onCollapse={toggleWatchlist} />
        </div>
      </>}
    </aside>
    <Dialog title="Watchlist" open={!desktop && watchlistDrawer === 'open'}
      initialFocus="[aria-label='Close Drawer']" onClose={() => setWatchlistDrawer('closed')}>
      {!desktop && watchlistDrawer !== 'unused' && (
        <WatchlistSidebar selectedInstrumentId={selected.instrumentId}
          onSelectInstrument={handleSelectWatchlistItem} onClose={() => setWatchlistDrawer('closed')} />
      )}
    </Dialog>
    <DialogLayer active={modal}>{panel => <>
      {panel === 'indicators' && <ResearchIndicatorSettings model={research} catalog={catalog} onClose={() => setModal(null)} />}
      {panel === 'studies' && <StudySettings studies={studies} showProfile={showProfile} showSessions={showSessions}
        onFixedRange={drawing.canEdit ? () => {
          drawing.setOpen(true);
          drawing.setShow(true);
          drawing.choose('fixedProfile');
          setModal(null);
        } : undefined}
        onProfile={enabled => catalog.setEnabled('volumeProfile', enabled)} onSessions={enabled => catalog.setEnabled('sessionHighlighting', enabled)}
        onClose={() => setModal(null)} />}
      {panel === 'alerts' && <PriceAlertSettings model={alerts} price={source.mode === 'live' ? source.candles.at(-1)?.close : undefined}
        onClose={() => setModal(null)} />}
      {panel === 'chart' && <Dialog title="Chart settings" onClose={() => setModal(null)}>
        <div className="sv-chart-settings">
          <label><input type="checkbox" checked={preferences.grid !== false}
            onChange={event => chartPreference({ grid: event.target.checked })} /> Grid lines</label>
          <Select label="Display timezone" value={preferences.timezone ?? 'exchange'}
            options={[{ value: 'exchange', label: 'Exchange' }, { value: 'utc', label: 'UTC' }]}
            onChange={event => chartPreference({ timezone: event.target.value === 'utc' ? 'utc' : 'exchange' })} />
          <Button type="button" onClick={() => setModal('studies')}>Chart studies</Button>
          <Button type="button" onClick={() => setModal(null)}>Done</Button>
        </div>
      </Dialog>}
      {panel === 'date' && <Dialog title="Go to date" onClose={() => setModal(null)}>
        <form onSubmit={applyDate}>
          <DateTimeField value={date} onChange={setDate} />
          {message && <p role="alert">{message}</p>}
          <Button type="submit">Go to date</Button>
          <Button type="button" onClick={() => setModal(null)}>Cancel</Button>
        </form>
      </Dialog>}
    </>}</DialogLayer>
    {confirmSymbol && <Dialog title="Exit replay and switch symbol?" onClose={() => setConfirmSymbol(undefined)}>
      <div>
        <Button onClick={() => setConfirmSymbol(undefined)}>Keep replay</Button>
        <Button onClick={() => {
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
  const formatter = useMemo(() => {
    try {
      return new Intl.DateTimeFormat('en-GB', {
        timeZone: zone, hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
      });
    } catch { return null; }
  }, [zone]);
  if (!formatter) return null;
  const text = formatter.format(now);
  return <span aria-label={'Current time in ' + zone}>{text}</span>;
}

function Tool({ label, active, disabled, onClick }: {
  label: ChartAction; active?: boolean; disabled?: boolean; onClick: () => void;
}) {
  return <button type="button" aria-label={label} aria-pressed={active}
    aria-expanded={label === 'Watchlist' || label === 'Drawings' ? active : undefined}
    disabled={disabled} title={label} onClick={onClick}><ChartIcon name={label} />
    {['Indicators', 'Alert', 'Replay'].includes(label) && <span>{label}</span>}</button>;
}
