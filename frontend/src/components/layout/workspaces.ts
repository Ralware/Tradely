import { ScanSearch, BriefcaseBusiness, ChartCandlestick, FlaskConical, List, Newspaper, type LucideIcon } from 'lucide-react';

export const workspaces: ReadonlyArray<{ to: string; label: string; icon: LucideIcon }> = [
  { to: '/', label: 'Watchlist', icon: List },
  { to: '/superview', label: 'SuperView', icon: ChartCandlestick },
  { to: '/screener', label: 'Smart Screener', icon: ScanSearch },
  { to: '/portfolio', label: 'Portfolio', icon: BriefcaseBusiness },
  { to: '/backtesting', label: 'Backtesting', icon: FlaskConical },
  { to: '/news', label: 'News', icon: Newspaper },
];
