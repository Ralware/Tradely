import { useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from 'react';
import { useNavigate, useOutletContext } from 'react-router-dom';
import { useSelectedInstrument } from '../contexts/SelectedInstrumentContext';
import { useChartCandles } from '../hooks/useChartCandles';
import { useResearchIndicators } from '../hooks/useResearchIndicators';
import { ResearchChart, type ResearchChartControls, type ResearchSource } from '../components/charts/ResearchChart';
import { ResearchIndicatorSettings } from '../components/charts/ResearchIndicatorSettings';
import { ResearchWatchlist } from '../components/charts/ResearchWatchlist';
import { reconcileCandles, type ReconciledCandle } from '../components/charts/candleReconcile';
import { SymbolSelector } from '../components/instruments/SymbolSelector';
import { type ChartShellControls } from '../components/layout/AppShell';
import { MobileNavigationButton } from '../components/layout/WorkspaceHeader';
import { Button } from '../components/common/Button';
import { Dialog } from '../components/common/Dialog';
import { Icon, type IconName } from '../components/common/Icon';
import { compactTimeframe, defaultDaysFor } from '../utils/timeframes';
import { instrumentPath } from '../utils/navigation';
import { marketService } from '../services/marketService';
import { isDatasetIdentity, samePriceBasis } from '../services/datasetIdentity';
import { freezeTimeline, initialReplay, isReplaySession, replayReducer, replaySpeeds, type ReplaySpeed, type Timeline } from '../services/replayEngine';
import { readSuperView, saveSuperView } from '../services/superViewStore';
import { exchangeClock } from '../indicators/periods';
import { researchIndicators } from '../indicators/researchRegistry';
import '../styles/superview.css';

const day = 86_400_000;
const ranges = [['1D', 1], ['5D', 5], ['1M', 30], ['3M', 90], ['6M', 180], ['1Y', 365], ['5Y', 1825], ['All', 0]] as const;
const empty: ReconciledCandle[] = [];

export function SuperViewPage() {
  const selected = useSelectedInstrument();
  const { instrument, instrumentId, interval, market } = selected;
  const shell = useOutletContext<ChartShellControls>();
  const navigate = useNavigate();
  const controls = useRef<ResearchChartControls>(null);
  const [replay, dispatch] = useReducer(replayReducer, initialReplay);
  const [replayScope, setReplayScope] = useState('');
  const [sessionInterval, setSessionInterval] = useState('');
  const [replayTimezone, setReplayTimezone] = useState('UTC');
  const [history, setHistory] = useState<{ key: string; days: number }>();
  const [modal, setModal] = useState<'indicators' | 'watchlist' | 'chart' | 'date' | 'start' | null>(null);
  const [confirmSymbol, setConfirmSymbol] = useState<string>();
  const [date, setDate] = useState('');
  const [message, setMessage] = useState<string>();
  const [switching, setSwitching] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [preferences, setPreferences] = useState(readSuperView);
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
  const selectionBars = useMemo(() => selectingTimeline?.prefix(selectingTimeline.count - 1) ?? empty, [selectingTimeline]);
  const source = useMemo<ResearchSource>(() => replayRouting ? { mode: 'replay', candles: empty } : session
    ? { mode: 'replay', candles: revealed }
    : selecting ? { mode: 'replay', candles: selectionBars }
      : { mode: 'live', candles: liveBars, forming: live.forming, clockOffset: live.clockOffset, marketStatus: live.marketStatus },
  [Boolean(session), replayRouting, selecting, revealed, selectionBars, liveBars, live.forming, live.clockOffset, live.marketStatus]);
  const defaults = researchIndicators;
  const smc = research.data?.values.superview_smc_v1 ?? defaults.superview_smc_v1.defaults;
  const squeeze = research.data?.values.superview_squeeze_v1 ?? defaults.superview_squeeze_v1.defaults;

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
      switchRequest.current?.abort();
      pendingFrame.current = null;
      setSwitching(false);
      frozenFrames.current.clear();
      dispatch({ type: 'exit' });
    }
  }, [instrumentId, interval, replay.phase, replayScope, sessionInterval]);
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
  useEffect(() => {
    function keydown(event: KeyboardEvent) {
      const target = event.target;
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey
        || (target instanceof Element && target.closest('dialog, input, textarea, select, [contenteditable]'))
        || document.querySelector('dialog[open]')) return;
      if (event.key === 'Escape') {
        if (selecting) exitReplay();
        else if (shell.focused && !document.fullscreenElement) shell.setFocused(false);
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
  }, [session, selecting, shell.focused, shell.setFocused, switching]);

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
    navigate(instrumentPath({ instrument_id: id, market }, { workspace: '/superview', interval }));
  }

  function exitReplay() {
    switchRequest.current?.abort();
    pendingFrame.current = null;
    setSwitching(false);
    frozenFrames.current.clear();
    dispatch({ type: 'exit' });
    setMessage(undefined);
  }

  function chooseReplay() {
    if (!live.replayIdentity) return;
    const frozen = freezeTimeline(live.confirmed, live.replayIdentity);
    if (!frozen.count) {
      setMessage('Completed bars with authoritative close times are unavailable.');
      return;
    }
    frozenFrames.current.set(interval, frozen);
    setReplayScope(instrumentId);
    setSessionInterval(interval);
    setReplayTimezone(clockZone);
    setMessage(frozen.omitted ? frozen.omitted + ' historical bars lacked valid close times.' : undefined);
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
    navigate(instrumentPath(instrument, { workspace: '/superview', interval: next }));
  }

  function expandHistory() {
    if (live.loading || live.error || !live.history || live.history.truncated || session || selecting || historyDays >= 3650) return;
    setHistory({ key: viewKey, days: Math.min(3650, historyDays * 2) });
  }

  function dateDialog(kind: 'date' | 'start') {
    setDate('');
    setMessage(undefined);
    setModal(kind);
  }

  function applyDate(event: React.FormEvent) {
    event.preventDefault();
    const time = Date.parse(date + ':00Z');
    if (!Number.isFinite(time)) return;
    if (modal === 'start' && selectingTimeline) {
      const index = selectingTimeline.indexAt(time);
      if (index < 0 || time > selectingTimeline.closeAt(selectingTimeline.count - 1)) {
        setMessage('Choose a close time within the loaded historical range.');
        return;
      }
      dispatch({ type: 'start', index });
    } else if (!controls.current?.goTo(time / 1000)) {
      if (session || selecting || time > Date.now() || (Date.now() - time) / day > 3650 || live.history?.truncated) {
        setMessage('That date is outside the available chart history.');
        return;
      }
      const requested = Math.min(3650, Math.max(historyDays + 1, Math.ceil((Date.now() - time) / day) + 7));
      goToRequest.current = time / 1000;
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
    <header className="research-toolbar">
      {!shell.focused && <MobileNavigationButton {...shell} />}
      <SymbolSelector symbol={selected.symbol} onSelect={item => navigateSymbol(item.instrument_id)} />
      <div className="research-divider" />
      <label className="research-timeframe">
        <span className="sr-only">Timeframe</span>
        <select value={interval} disabled={!supported || switching} onChange={event => void chooseInterval(event.target.value)}>
          {selected.timeframes.map(frame => <option key={frame.id} value={frame.id}>{compactTimeframe(frame.id)}</option>)}
        </select>
      </label>
      <Tool label="Indicators" icon="chart" onClick={() => {
        if (session) dispatch({ type: 'pause' });
        setModal('indicators');
      }} />
      <Tool label="Replay" active={Boolean(selecting || session)} icon="chevronLeft" disabled={!session && !selecting && !live.history}
        onClick={() => session || selecting ? exitReplay() : chooseReplay()} />
      <Tool label="Watchlist" icon="star" onClick={() => setModal('watchlist')} />
      <span className="research-spacer" />
      <Tool label="Chart settings" icon="settings" onClick={() => setModal('chart')} />
      <Tool label={shell.focused ? 'Exit focus mode' : 'Focus mode'} icon="sidebar" active={shell.focused}
        onClick={() => shell.setFocused(!shell.focused)} />
    </header>
    <div className="research-main">
      <ResearchChart ref={controls} source={source} viewKey={viewKey + (session ? '.replay' : '')}
        instrument={selected.symbol ? [selected.symbol, compactTimeframe(interval), selected.exchange].filter(Boolean).join(' · ') : ''}
        timeframe={interval} market={market} exchange={selected.exchange} grid={preferences.grid !== false} timezone={clockZone}
        metadata={session || selecting ? instrument : live.history?.priceMetadata ?? instrument}
        smc={smc} squeeze={squeeze} selecting={selecting} onOlder={expandHistory}
        onSelectStart={time => {
          const index = selectingTimeline?.indexOfOpen(time) ?? -1;
          if (index >= 0) dispatch({ type: 'start', index });
        }} />
      {!source.candles.length && <div className="research-empty">
        <strong>{selected.loading || live.loading ? 'Loading chart…' : selected.symbol ? 'Chart unavailable' : 'Choose a symbol to open SuperView'}</strong>
        {(selected.error || live.error || (instrument && !supported)) &&
          <span>{selected.error ?? live.error ?? 'This listing has no supported historical candle feed.'}</span>}
        {live.error && <Button onClick={live.retry}>Retry</Button>}
      </div>}
    </div>
    <footer className="research-footer">
      {selecting ? <div className="research-replay" aria-label="Select replay start">
        <span>Click a completed candle</span>
        <button type="button" onClick={() => dateDialog('start')}>Start by date</button>
        <button type="button" onClick={exitReplay}>Cancel</button>
      </div> : session ? <div className="research-replay" aria-label="Replay controls">
        <button type="button" disabled={switching} onClick={() => dispatch({ type: 'restart' })}>Restart</button>
        <button type="button" disabled={switching} aria-label="Previous candle" onClick={() => dispatch({ type: 'step', direction: -1 })}>◀</button>
        <button type="button" disabled={switching || session.phase === 'REPLAY_FINISHED'} onClick={() => dispatch({ type: 'toggle' })}>
          {session.phase === 'REPLAY_PLAYING' ? 'Pause' : 'Play'}
        </button>
        <button type="button" disabled={switching} aria-label="Next candle" onClick={() => dispatch({ type: 'step', direction: 1 })}>▶</button>
        <label><span className="sr-only">Playback speed</span><select value={session.speed}
          onChange={event => dispatch({ type: 'speed', speed: Number(event.target.value) as ReplaySpeed })}>
          {replaySpeeds.map(speed => <option key={speed} value={speed}>{speed}×</option>)}
        </select></label>
        <output className="num">{replayClose && new Intl.DateTimeFormat(undefined, { timeZone: clockZone, dateStyle: 'medium', timeStyle: 'short' }).format(replayClose)}</output>
        {session.phase === 'REPLAY_FINISHED' && <span role="status">End of data</span>}
        {switching && <span role="status">Checking timeframe…</span>}
        <button type="button" onClick={exitReplay}>Exit replay</button>
      </div> : <div className="research-ranges" aria-label="Chart date ranges">
        {ranges.map(([title, days]) => <button type="button" key={title} onClick={() => selectRange(days)} disabled={!source.candles.length}>{title}</button>)}
      </div>}
      <span className="research-spacer" />
      <div className="research-footer-tools">
        <button type="button" onClick={() => dateDialog('date')} disabled={!source.candles.length}>Go to date</button>
        <button type="button" onClick={() => controls.current?.fit()} disabled={!source.candles.length}>Fit</button>
        <span>{clockZone}</span>
        {!session && !selecting && supported && <span className="research-freshness" title={[live.history?.source, live.freshness, live.marketStatus].filter(Boolean).join(' · ')}>
          {live.marketStatus === 'closed' ? 'Market closed' : live.freshness.replaceAll('_', ' ')}
        </span>}
      </div>
    </footer>
    {message && modal !== 'start' && modal !== 'date' && <div className="research-message" role="status">
      {message}<button type="button" aria-label="Dismiss" onClick={() => setMessage(undefined)}>×</button>
    </div>}
    {modal === 'indicators' && <ResearchIndicatorSettings model={research} onClose={() => setModal(null)} />}
    {modal === 'watchlist' && <ResearchWatchlist instrument={instrument} replay={Boolean(session || selecting)} onSelect={navigateSymbol} onClose={() => setModal(null)} />}
    {modal === 'chart' && <Dialog title="Chart settings" onClose={() => setModal(null)}>
      <div className="research-chart-settings">
        <label><input type="checkbox" checked={preferences.grid !== false}
          onChange={event => chartPreference({ grid: event.target.checked })} /> Grid lines</label>
        <label>Display timezone <select value={preferences.timezone ?? 'exchange'}
          onChange={event => chartPreference({ timezone: event.target.value === 'utc' ? 'utc' : 'exchange' })}>
          <option value="exchange">Exchange</option><option value="utc">UTC</option>
        </select></label>
        <Button type="button" onClick={() => {
          const request = fullscreen ? document.exitFullscreen() : document.documentElement.requestFullscreen();
          void request.then(() => setModal(null)).catch(() => { setMessage('Fullscreen is unavailable in this browser.'); setModal(null); });
        }}>{fullscreen ? 'Exit fullscreen' : 'Enter fullscreen'}</Button>
        <Button type="button" onClick={() => setModal(null)}>Done</Button>
      </div>
    </Dialog>}
    {(modal === 'date' || modal === 'start') && <Dialog title={modal === 'start' ? 'Start replay by close time' : 'Go to date'} onClose={() => setModal(null)}>
      <form className="research-chart-settings" onSubmit={applyDate}>
        <label>Date and time (UTC) <input type="datetime-local" value={date} onChange={event => setDate(event.target.value)} required /></label>
        {message && <p role="alert">{message}</p>}
        <Button variant="primary" type="submit">{modal === 'start' ? 'Start replay' : 'Go to date'}</Button>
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
          navigate(instrumentPath({ instrument_id: id, market }, { workspace: '/superview', interval }));
        }}>Exit and switch</Button>
      </div>
    </Dialog>}
  </section>;
}

function Tool({ label, icon, active, disabled, onClick }: {
  label: string; icon: IconName; active?: boolean; disabled?: boolean; onClick: () => void;
}) {
  return <button type="button" className="research-tool" aria-label={label} aria-pressed={active}
    data-tooltip={label} disabled={disabled} onClick={onClick}><Icon name={icon} size={15} /><span>{label}</span></button>;
}
