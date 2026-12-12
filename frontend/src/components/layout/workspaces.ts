import type { IconName } from '../common/Icon';

export const workspaces: ReadonlyArray<{ to: string; label: string; icon: IconName; end: boolean }> = [
  { to: '/', label: 'Watchlist', icon: 'star', end: true },
  { to: '/analysis', label: 'Analytics', icon: 'chart', end: true },
  { to: '/superview', label: 'SuperView', icon: 'chart', end: true },
  { to: '/portfolio', label: 'Portfolio', icon: 'portfolio', end: true },
  { to: '/backtesting', label: 'Backtesting', icon: 'flask', end: true },
  { to: '/news', label: 'News', icon: 'news', end: true },
];
