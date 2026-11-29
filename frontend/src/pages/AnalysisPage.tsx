import { useLayoutEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useSelectedInstrument } from "../contexts/SelectedInstrumentContext";
import { AnalysisWorkspace } from "../components/analysis/AnalysisWorkspace";
import { AnalysisWatchlist } from "../components/analysis/AnalysisWatchlist";
import { StockNewsPreview } from "../components/analysis/StockNewsPreview";
import type { WatchlistItem } from "../types/api";
import { instrumentPath } from "../utils/navigation";
import { Icon } from "../components/common/Icon";

export function AnalysisPage() {
  const navigate = useNavigate();
  const selected = useSelectedInstrument();
  const [expanded, setExpanded] = useState(() => {
    try { return localStorage.getItem('tradely.analytics.watchlist.v1') !== 'collapsed'; } catch { return true; }
  });
  function toggleWatchlist() {
    const next = !expanded;
    setExpanded(next);
    try { localStorage.setItem('tradely.analytics.watchlist.v1', next ? 'expanded' : 'collapsed'); } catch { /* Session preference still works. */ }
  }
  const [drawerOpen, setDrawerOpen] = useState(false);

  const drawer = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement>(null);

  useLayoutEffect(() => {
    if (!drawerOpen) return;
    const dialog = drawer.current;
    dialog?.showModal();
    const desktop = window.matchMedia('(min-width: 1280px)');
    const onResize = () => { if (desktop.matches) setDrawerOpen(false); };
    desktop.addEventListener('change', onResize);
    return () => {
      desktop.removeEventListener('change', onResize);
      dialog?.close();
      opener.current?.focus();
    };
  }, [drawerOpen]);

  function handleSelectInstrument(item: WatchlistItem) {
    setDrawerOpen(false);
    if (item.instrument_id) {
      navigate(
        instrumentPath(
          { instrument_id: item.instrument_id, market: item.market },
          { interval: selected.interval, days: selected.days },
        ),
      );
    } else {
      navigate(
        instrumentPath(
          {
            instrument_id: `${item.market}:${item.exchange}:${item.symbol}`,
            market: item.market,
          },
          { interval: selected.interval, days: selected.days },
        ),
      );
    }
  }

  return (
    <div className="tv-analysis-page flex h-full w-full overflow-hidden">
      {/* Center Main Analysis Workspace */}
      <div className="tv-analysis-main h-full min-w-0 flex-1 overflow-y-auto px-3 py-3 lg:px-4">
        {/* Mobile/Tablet Right-Watchlist Toggle Button */}
        <div className="mb-2 flex justify-end xl:hidden">
          <button
            type="button"
            ref={opener}
            aria-haspopup="dialog"
            onClick={() => setDrawerOpen(true)}
            className="tv-analysis-watchlist-toggle inline-flex items-center gap-1.5 rounded-md border border-terminal-border bg-terminal-panel px-2.5 py-1.5 text-2xs font-medium text-terminal-muted transition-colors hover:text-terminal-text"
          >
            <Icon name="star" size={13} />
            <span>Watchlist</span>
          </button>
        </div>

        <div className="mb-2 hidden justify-end xl:flex">
          <button type="button" aria-label={expanded ? 'Collapse watchlist' : 'Expand watchlist'} aria-expanded={expanded} aria-controls="analytics-watchlist"
            onClick={toggleWatchlist} className="flex items-center gap-1.5 rounded border border-terminal-border px-2 py-1 text-2xs text-terminal-muted hover:bg-terminal-hover hover:text-terminal-text">
            <Icon name={expanded ? 'chevronRight' : 'chevronLeft'} size={12} />Watchlist
          </button>
        </div>
        <AnalysisWorkspace />
        {selected.instrumentId ? (
          <div className="mt-3 w-full">
            <StockNewsPreview instrumentId={selected.instrumentId} symbol={selected.symbol} />
          </div>
        ) : null}
      </div>

      {/* Desktop Fixed Right-Hand Watchlist Sidebar */}
      <aside id="analytics-watchlist" aria-label="Analytics watchlist" className="tv-watchlist-rail" data-expanded={expanded} inert={!expanded}>
        <div className="tv-watchlist-panel">
        <AnalysisWatchlist
          selectedInstrumentId={selected.instrumentId}
          onSelectInstrument={handleSelectInstrument}
        />
        </div>
      </aside>

      {/* Mobile/Tablet Watchlist Slide-out Drawer */}
      {drawerOpen ? (
        <dialog
          ref={drawer}
          aria-label="Watchlist"
          onCancel={event => { event.preventDefault(); setDrawerOpen(false); }}
          onMouseDown={event => {
            if (event.target === event.currentTarget && event.clientX < event.currentTarget.getBoundingClientRect().left) {
              setDrawerOpen(false);
            }
          }}
          className="modal-panel tv-analysis-watchlist-drawer"
        >
          <div className="flex h-full flex-col">
            <AnalysisWatchlist
              selectedInstrumentId={selected.instrumentId}
              onSelectInstrument={handleSelectInstrument}
              onClose={() => setDrawerOpen(false)}
            />
          </div>
        </dialog>
      ) : null}
    </div>
  );
}
