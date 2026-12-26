import { Suspense, useEffect, useRef, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { Dialog } from '../common/Dialog';
import { Icon } from '../common/Icon';
import { TooltipLayer } from '../common/Tooltip';
import { Sidebar, TradelyMark, WorkspaceNavigation } from './Sidebar';
import { readSidebarExpanded, saveSidebarExpanded } from './sidebarPreference';
import { WorkspaceBoundary } from './WorkspaceBoundary';
import { WorkspaceLoading } from './WorkspaceLoading';
import { ThemeToggle } from './ThemeToggle';
import { workspaces } from './workspaces';

export interface ChartShellControls {
  drawerOpen: boolean;
  onOpenDrawer: () => void;
  focused: boolean;
  setFocused: (focused: boolean) => void;
}

export function AppShell() {
  const { pathname } = useLocation();
  const [expanded, setExpanded] = useState(readSidebarExpanded);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [chartExpanded, setChartExpanded] = useState(false);
  const [focused, setFocused] = useState(false);
  const main = useRef<HTMLElement>(null);
  const restoreAfterNavigation = useRef<string | null>(null);

  const chartWorkspace = pathname === '/superview';
  useEffect(() => {
    if (!chartWorkspace) setFocused(false);
  }, [chartWorkspace]);

  useEffect(() => saveSidebarExpanded(expanded), [expanded]);
  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 640px)');
    const closeOnDesktop = () => { if (desktop.matches) setDrawerOpen(false); };
    const closeOnHistory = () => setDrawerOpen(false);
    desktop.addEventListener('change', closeOnDesktop);
    window.addEventListener('popstate', closeOnHistory);
    return () => {
      desktop.removeEventListener('change', closeOnDesktop);
      window.removeEventListener('popstate', closeOnHistory);
    };
  }, []);
  useEffect(() => {
    const name = workspaces.find(({ to }) => to === pathname)?.label;
    document.title = name ? `${name} · Tradely` : 'Tradely';
  }, [pathname]);

  useEffect(() => {
    if (drawerOpen || restoreAfterNavigation.current === null || restoreAfterNavigation.current === pathname || !main.current) return;
    const root = main.current;
    const focus = () => {
      const trigger = root.querySelector<HTMLButtonElement>('.workstation-mobile-trigger');
      if (!trigger || trigger.getClientRects().length === 0) return false;
      trigger.focus({ preventScroll: true });
      restoreAfterNavigation.current = null;
      return true;
    };
    if (focus()) return;
    const observer = new MutationObserver(() => { if (focus()) observer.disconnect(); });
    observer.observe(root, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [drawerOpen, pathname]);

  const closeDrawer = () => setDrawerOpen(false);
  const chartShell: ChartShellControls = { drawerOpen, onOpenDrawer: () => setDrawerOpen(true), focused, setFocused };
  return (
    <div className="workstation-shell" data-chart-workspace={chartWorkspace || undefined}>
      <a className="skip-link" href="#main-content">Skip to main content</a>
      {(!chartWorkspace || !focused) && <Sidebar expanded={chartWorkspace ? chartExpanded : expanded}
        placement={chartWorkspace ? 'right' : 'left'}
        onToggle={() => chartWorkspace ? setChartExpanded(value => !value) : setExpanded(value => !value)} />}
      <div className="workstation-content">
        <main ref={main} className="app-main min-h-0 min-w-0 flex-1 overflow-hidden" id="main-content" tabIndex={-1}>
          <WorkspaceBoundary key={pathname} route={pathname}>
          <Suspense fallback={<WorkspaceLoading pathname={pathname} />}>
            <div className="workstation-route"><Outlet context={chartShell} /></div>
          </Suspense>
          </WorkspaceBoundary>
        </main>
      </div>
      <Dialog open={drawerOpen} onClose={closeDrawer} title="Navigation" hiddenTitle
        initialFocus="[aria-current='page']" className="workstation-mobile-drawer">
        <div className="workstation-drawer-heading">
          <TradelyMark />
          <span>Tradely</span>
          <button type="button" className="workstation-icon-button" onClick={closeDrawer} aria-label="Close navigation">
            <Icon name="close" size={19} />
          </button>
        </div>
        <WorkspaceNavigation onNavigate={() => {
          restoreAfterNavigation.current = pathname;
          closeDrawer();
        }} />
        <div className="workstation-sidebar-footer">
          <ThemeToggle />
        </div>
      </Dialog>
      <TooltipLayer />
    </div>
  );
}
