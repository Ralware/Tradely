import { TooltipLayer } from '../common/Tooltip';
import { Suspense } from 'react';
import { LoadingPanel } from '../common/States';
import { Outlet } from 'react-router-dom';
import { TopNav } from './TopNav';

export function AppShell() {
  return (
    <div className="flex h-dvh min-h-0 w-full flex-col overflow-hidden bg-terminal-bg text-terminal-text">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <TopNav />
      <TooltipLayer />
      <main className="app-main min-h-0 min-w-0 flex-1 overflow-hidden" id="main-content">
        <Suspense fallback={<LoadingPanel label="Loading page" />}><Outlet /></Suspense>
      </main>
    </div>
  );
}
