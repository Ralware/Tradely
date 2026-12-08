import { useEffect, useRef, useState, type CSSProperties, type PointerEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useSelectedInstrument } from '../contexts/SelectedInstrumentContext';
import { AnalysisWorkspace } from '../components/analysis/AnalysisWorkspace';
import { AnalysisWatchlist } from '../components/analysis/AnalysisWatchlist';
import { MarketSyncStatus } from '../components/analysis/MarketSyncStatus';
import { StockNewsPreview } from '../components/analysis/StockNewsPreview';
import { Dialog } from '../components/common/Dialog';
import { Icon } from '../components/common/Icon';
import type { WatchlistItem } from '../types/api';
import { instrumentPath } from '../utils/navigation';

const DESKTOP = '(min-width: 1280px)';
const WATCHLIST_PREF = 'tradely.analytics.watchlist.v1';
const WIDTH_PREF = 'tradely.analytics.watchlist.width';
const MIN_WIDTH = 240;
const MAX_WIDTH = 400;
const DEFAULT_WIDTH = 292;

function clampWidth(width: number): number {
  return Math.round(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, width)));
}

function initialWidth(): number {
  try {
    const value = Number(localStorage.getItem(WIDTH_PREF));
    return Number.isFinite(value) && value >= MIN_WIDTH ? clampWidth(value) : DEFAULT_WIDTH;
  } catch {
    return DEFAULT_WIDTH;
  }
}

export function AnalysisPage() {
  const navigate = useNavigate();
  const selected = useSelectedInstrument();
  const [expanded, setExpanded] = useState(() => {
    try { return localStorage.getItem(WATCHLIST_PREF) !== 'collapsed'; } catch { return true; }
  });
  const [width, setWidth] = useState(initialWidth);
  const [desktop, setDesktop] = useState(() => window.matchMedia(DESKTOP).matches);
  const [drawer, setDrawer] = useState<'unused' | 'open' | 'closed'>('unused');
  const railRef = useRef<HTMLElement>(null);
  const drag = useRef<{ startX: number; startWidth: number; width: number; frame: number | null } | null>(null);

  useEffect(() => {
    const desktopMedia = window.matchMedia(DESKTOP);
    const onResize = () => {
      setDesktop(desktopMedia.matches);
      if (desktopMedia.matches) setDrawer((value) => value === 'open' ? 'closed' : value);
    };
    desktopMedia.addEventListener('change', onResize);
    return () => {
      desktopMedia.removeEventListener('change', onResize);
      if (drag.current?.frame != null) cancelAnimationFrame(drag.current.frame);
    };
  }, []);

  function toggleWatchlist() {
    const next = !expanded;
    setExpanded(next);
    try { localStorage.setItem(WATCHLIST_PREF, next ? 'expanded' : 'collapsed'); } catch { /* Session preference remains available. */ }
  }

  function saveWidth(next: number) {
    const value = clampWidth(next);
    setWidth(value);
    // The DOM property may already hold a drag preview, even if the final
    // size equals the previous React state.
    railRef.current?.style.setProperty('--watchlist-width', `${value}px`);
    try { localStorage.setItem(WIDTH_PREF, String(value)); } catch { /* Session preference remains available. */ }
  }

  function beginResize(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || drag.current || !railRef.current) return;
    event.currentTarget.focus({ preventScroll: true });
    event.currentTarget.setPointerCapture(event.pointerId);
    const startWidth = railRef.current.getBoundingClientRect().width;
    drag.current = { startX: event.clientX, startWidth, width: startWidth, frame: null };
    railRef.current.dataset.resizing = 'true';
    event.preventDefault();
  }

  function resize(event: PointerEvent<HTMLDivElement>) {
    const active = drag.current;
    if (!active) return;
    active.width = clampWidth(active.startWidth + active.startX - event.clientX);
    if (active.frame !== null) return;
    active.frame = requestAnimationFrame(() => {
      active.frame = null;
      railRef.current?.style.setProperty('--watchlist-width', `${active.width}px`);
    });
  }

  function endResize() {
    const active = drag.current;
    if (!active) return;
    if (active.frame !== null) cancelAnimationFrame(active.frame);
    drag.current = null;
    saveWidth(active.width);
    if (railRef.current) delete railRef.current.dataset.resizing;
  }

  function handleSelectInstrument(item: WatchlistItem) {
    if (drawer === 'open') setDrawer('closed');
    navigate(instrumentPath(
      { instrument_id: item.instrument_id ?? `${item.market}:${item.exchange}:${item.symbol}`, market: item.market },
      { interval: selected.interval, days: selected.days },
    ));
  }

  return (
    <div className="tv-analysis-page flex h-full w-full overflow-hidden">
      <div className="tv-analysis-main h-full min-w-0 flex-1 overflow-y-auto px-3 pb-3 pt-2 lg:px-4">
        <div className="mb-2 flex justify-end xl:hidden">
          <button
            type="button"
            aria-haspopup="dialog"
            aria-expanded={drawer === 'open'}
            onClick={() => setDrawer('open')}
            className="tv-analysis-watchlist-toggle inline-flex items-center gap-1.5 rounded border border-terminal-border bg-terminal-panel px-2.5 py-1.5 text-2xs font-medium text-terminal-muted transition-colors hover:bg-terminal-hover hover:text-terminal-text"
          >
            <Icon name="star" size={13} />
            Watchlist
          </button>
        </div>
        {!selected.instrumentId && !expanded ? (
          <button type="button" onClick={toggleWatchlist} aria-controls="analytics-watchlist" aria-expanded={false}
            className="mb-2 hidden items-center gap-1 rounded border border-terminal-border px-2 py-1 text-2xs text-terminal-muted hover:bg-terminal-hover hover:text-terminal-text xl:inline-flex">
            <Icon name="chevronLeft" size={12} /> Expand watchlist
          </button>
        ) : null}
        <AnalysisWorkspace watchlistExpanded={expanded} onToggleWatchlist={toggleWatchlist} />
        {selected.instrumentId ? (
          <div className="mt-3"><StockNewsPreview key={selected.instrumentId} instrumentId={selected.instrumentId} symbol={selected.symbol} /></div>
        ) : null}
        <div className="mt-3"><MarketSyncStatus /></div>
      </div>

      <aside id="analytics-watchlist" ref={railRef} aria-label="Analytics watchlist"
        className="tv-watchlist-rail" data-expanded={expanded} inert={!expanded}
        style={{ '--watchlist-width': `${width}px` } as CSSProperties}>
        {desktop && <>
          <div className="tv-watchlist-divider" role="separator" aria-label="Resize analytics watchlist"
            aria-orientation="vertical" aria-controls="analytics-watchlist-panel" aria-valuemin={MIN_WIDTH}
            aria-valuemax={MAX_WIDTH} aria-valuenow={width} aria-valuetext={`${width} pixels`} tabIndex={expanded ? 0 : -1}
            onPointerDown={beginResize} onPointerMove={resize} onLostPointerCapture={endResize}
            onPointerUp={endResize} onPointerCancel={endResize}
            onKeyDown={(event) => {
              const sizes: Record<string, number> = {
                ArrowLeft: width + 12, ArrowRight: width - 12, Home: MIN_WIDTH, End: MAX_WIDTH,
              };
              const next = sizes[event.key];
              if (next === undefined) return;
              event.preventDefault();
              saveWidth(next);
            }} />
          <div className="tv-watchlist-panel" id="analytics-watchlist-panel">
            <AnalysisWatchlist selectedInstrumentId={selected.instrumentId} onSelectInstrument={handleSelectInstrument} />
          </div>
        </>}
      </aside>

      <Dialog title="Watchlist" hiddenTitle open={!desktop && drawer === 'open'}
        initialFocus=".analytics-watchlist-close" onClose={() => setDrawer('closed')}
        className="tv-analysis-watchlist-drawer">
        {!desktop && drawer !== 'unused' && (
          <AnalysisWatchlist selectedInstrumentId={selected.instrumentId}
            onSelectInstrument={handleSelectInstrument} onClose={() => setDrawer('closed')} />
        )}
      </Dialog>
    </div>
  );
}
