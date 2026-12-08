import { Suspense, useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { Dialog } from '../common/Dialog';
import { Icon } from '../common/Icon';
import { TooltipLayer } from '../common/Tooltip';
import { Sidebar, TradelyMark, WorkspaceNavigation } from './Sidebar';
import { readSidebarExpanded, saveSidebarExpanded } from './sidebarPreference';
import { WorkspaceHeader } from './WorkspaceHeader';
import { WorkspaceLoading } from './WorkspaceLoading';
import { workspaces } from './workspaces';

export function AppShell() {
  const { pathname } = useLocation();
  const [expanded, setExpanded] = useState(readSidebarExpanded);
  const [drawerOpen, setDrawerOpen] = useState(false);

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

  const closeDrawer = () => setDrawerOpen(false);
  return (
    <div className="workstation-shell">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <Sidebar expanded={expanded} onToggle={() => setExpanded(value => !value)} />
      <div className="workstation-content">
        <WorkspaceHeader drawerOpen={drawerOpen} onOpenDrawer={() => setDrawerOpen(true)} />
        <main className="app-main min-h-0 min-w-0 flex-1 overflow-hidden" id="main-content" tabIndex={-1}>
          <Suspense key={pathname} fallback={<WorkspaceLoading pathname={pathname} />}>
            <div className="workstation-route"><Outlet /></div>
          </Suspense>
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
        <WorkspaceNavigation onNavigate={closeDrawer} />
      </Dialog>
      <TooltipLayer />
    </div>
  );
}
