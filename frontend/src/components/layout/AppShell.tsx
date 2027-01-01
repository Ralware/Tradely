import { Download } from 'lucide-react';
import { Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { WorkspaceBoundary } from './WorkspaceBoundary';
import { workspaces } from './workspaces';

export interface ChartShellControls {
  focused: boolean;
  setFocused: (focused: boolean) => void;
}

export function AppShell() {
  const { pathname } = useLocation();
  const navigation = useRef<HTMLElement>(null);
  const previous = useRef<HTMLElement | null>(null);
  useLayoutEffect(() => {
    const current = navigation.current?.querySelector<HTMLElement>('[aria-current=page]') ?? null;
    const last = previous.current;
    previous.current = current;
    // SuperView replaces the sidebar. Avoid a forced layout of the new chart
    // just to measure an indicator that won't be visible.
    if (pathname === '/superview' || last?.getAttribute('href') === '/superview') return;
    if (!current || typeof current.animate !== 'function' || !last?.offsetParent || !current.offsetParent ||
        !window.matchMedia('(prefers-reduced-motion: no-preference)').matches) return;
    const style = getComputedStyle(current);
    const indicator = current.animate([
      { transform: `translate(${last.offsetLeft - current.offsetLeft}px, ${last.offsetTop - current.offsetTop}px)` },
      { transform: 'none' },
    ], { pseudoElement: '::before', duration: parseFloat(style.getPropertyValue('--motion-normal')),
      easing: style.getPropertyValue('--ease-standard').trim() });
    return () => indicator.cancel();
  }, [pathname]);
  const [focused, setFocused] = useState(false);
  useEffect(() => {
    document.title = workspaces.find(page => page.to === pathname)?.label ?? 'Tradely';
    if (pathname !== '/superview') setFocused(false);
  }, [pathname]);

  return <div className={focused ? 'app focused' : 'app'}>
    {!focused && <>
      <a className="skip" href="#main">Skip to main content</a>
      <div className="sidebar">
        <div className="brand">
          <svg viewBox="0 0 28 28" aria-hidden="true">
            <path fill="currentColor" d="M2 4h24l-3 5H13l-3 6H5l3-6H2zm14 8h6l-7 12H9z" />
          </svg>
          <span>Tradely</span>
        </div>
        <nav ref={navigation} aria-label="Main">
          {workspaces.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} end title={pathname === '/superview' ? label : undefined}>
              <Icon aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <a className="backup" href="/preferences.html" title="Browser backup">
          <Download aria-hidden="true" />
          <span>Browser backup</span>
        </a>
      </div>
    </>}
    <main id="main" tabIndex={-1}>
      <WorkspaceBoundary key={pathname} route={pathname}>
        <Suspense fallback={<p className="loading-panel" role="status">Loading...</p>}>
          <Outlet context={{ focused, setFocused }} />
        </Suspense>
      </WorkspaceBoundary>
    </main>
  </div>;
}
