import type { CSSProperties, MouseEvent } from 'react';
import { Link, NavLink, matchPath, useLocation } from 'react-router-dom';
import logo from '../../../logo.png';
import { Icon } from '../common/Icon';
import { ThemeToggle } from './ThemeToggle';
import { workspaces } from './workspaces';

export function TradelyMark() {
  return <img className="workstation-brand-mark" src={logo} width={29} height={29} alt="" />;
}

export function WorkspaceNavigation({
  collapsed = false,
  onNavigate,
}: {
  collapsed?: boolean;
  onNavigate?: () => void;
}) {
  const { pathname } = useLocation();
  const activeIndex = workspaces.findIndex(({ to, end }) => matchPath({ path: to, end }, pathname));

  function handleClick(event: MouseEvent<HTMLAnchorElement>) {
    if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.altKey && !event.shiftKey) onNavigate?.();
  }

  return (
    <nav aria-label="Main navigation" className="workstation-nav"
      style={{ '--active-nav-index': Math.max(0, activeIndex) } as CSSProperties}>
      <span className="workstation-nav-indicator" data-visible={activeIndex >= 0} aria-hidden="true" />
      {workspaces.map(({ to, label, icon, end }) => (
        <NavLink to={to} end={end} key={to} onClick={handleClick} aria-label={label}
          className="workstation-nav-link" data-tooltip={collapsed ? label : undefined} data-tooltip-side="right">
          <Icon name={icon} size={17} />
          <span className="workstation-nav-label" aria-hidden="true">{label}</span>
        </NavLink>
      ))}
    </nav>
  );
}

export function Sidebar({ expanded, onToggle, placement = 'left' }: {
  expanded: boolean;
  onToggle: () => void;
  placement?: 'left' | 'right';
}) {
  return (
    <aside className="workstation-sidebar" data-expanded={expanded} data-placement={placement} aria-label="Application sidebar">
      <Link to="/" className="workstation-brand" aria-label="Tradely home">
        <TradelyMark />
        <span className="workstation-nav-label" aria-hidden="true">Tradely</span>
      </Link>
      <WorkspaceNavigation collapsed={!expanded} />
      <div className="workstation-sidebar-footer">
        <ThemeToggle collapsed={!expanded} />
        <button type="button" className="workstation-nav-link workstation-sidebar-toggle" onClick={onToggle}
          aria-expanded={expanded} aria-label={expanded ? 'Collapse sidebar' : 'Expand sidebar'}
          data-tooltip={expanded ? undefined : 'Expand sidebar'} data-tooltip-side="right">
          <Icon name="sidebar" size={17} />
          <span className="workstation-nav-label" aria-hidden="true">Collapse sidebar</span>
        </button>
      </div>
    </aside>
  );
}
