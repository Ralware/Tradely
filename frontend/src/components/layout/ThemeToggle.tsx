import { Icon } from '../common/Icon';
import { setThemeMode, useThemeMode } from '../../styles/theme';

/** Sidebar footer control that switches between the dark (default) and light themes. */
export function ThemeToggle({ collapsed = false }: { collapsed?: boolean }) {
  const mode = useThemeMode();
  const next = mode === 'dark' ? 'light' : 'dark';
  const label = next === 'light' ? 'Switch to light theme' : 'Switch to dark theme';
  return (
    <button type="button" className="workstation-nav-link workstation-sidebar-toggle" onClick={() => setThemeMode(next)}
      aria-label={label} aria-pressed={mode === 'light'}
      data-tooltip={collapsed ? label : undefined} data-tooltip-side="right">
      <Icon name={mode === 'dark' ? 'sun' : 'moon'} size={17} />
      <span className="workstation-nav-label" aria-hidden="true">{next === 'light' ? 'Light theme' : 'Dark theme'}</span>
    </button>
  );
}
