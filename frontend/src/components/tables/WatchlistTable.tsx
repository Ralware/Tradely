import { memo, useCallback, useId, useMemo, useRef, useState } from 'react';
import type { MouseEvent } from 'react';
import type { Quote, WatchlistItem } from '../../types/api';
import { cn, decimalFormatter, formatPercent, toneForNumber } from '../../utils/format';
import { buildWatchlistRows, sortWatchlistRows } from '../../utils/watchlistSort';
import type { WatchlistSort, WatchlistSortColumn } from '../../utils/watchlistSort';
import { Icon } from '../common/Icon';
import { AnchoredPopover } from '../common/AnchoredPopover';
import { EmptyState } from '../common/States';
import { Sparkline } from '../charts/Sparkline';
import { quoteDayChange, quoteDayChangePct } from '../../utils/quotes';
import { tokens } from '../../styles/theme';

export interface WatchlistTableProps {
  items: WatchlistItem[];
  quotes?: Map<string, Quote>;
  sparklines?: Map<string, number[]>;
  sort: WatchlistSort | null;
  onSort: (column: WatchlistSortColumn) => void;
  removing?: string | null;
  onRemove: (item: WatchlistItem) => void;
  onRowClick?: (item: WatchlistItem) => void;
  onSuperView?: (item: WatchlistItem) => void;
}

function toneClass(value: number | null | undefined): string {
  const tone = toneForNumber(value);
  if (tone === 'positive') return 'text-terminal-green';
  if (tone === 'negative') return 'text-terminal-red';
  return 'text-terminal-muted';
}

function formatPrice(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  if (value >= 1000) return decimalFormatter(2, 2, 'en-US').format(value);
  if (value >= 1) return decimalFormatter(2, 4, 'en-US').format(value);
  return decimalFormatter(4, 6, 'en-US').format(value);
}

function formatSignedChange(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  const prefix = value > 0 ? '+' : '';
  if (Math.abs(value) >= 1) return prefix + decimalFormatter(2, 2, 'en-US').format(value);
  return prefix + value.toFixed(value === 0 ? 2 : Math.abs(value) < 0.01 ? 4 : 2);
}

export function WatchlistTable({
  items,
  quotes,
  sparklines,
  sort,
  onSort,
  removing,
  onRemove,
  onRowClick,
  onSuperView,
}: WatchlistTableProps) {
  const menuOpener = useRef<HTMLButtonElement | null>(null);
  const menuId = useId();
  const [menuKey, setMenuKey] = useState<string | null>(null);
  const rows = useMemo(() => {
    const built = buildWatchlistRows(items, quotes);
    return sort ? sortWatchlistRows(built, sort.column, sort.direction) : built;
  }, [items, quotes, sort]);
  const menuRow = menuKey ? rows.find((row) => row.key === menuKey) ?? null : null;
  function dismissMenu(restoreFocus = false) {
    setMenuKey(null);
    if (restoreFocus) menuOpener.current?.focus({ preventScroll: true });
  }
  const toggleMenu = useCallback((event: MouseEvent<HTMLButtonElement>, key: string) => {
    event.stopPropagation();
    menuOpener.current = event.currentTarget;
    setMenuKey((current) => current === key ? null : key);
  }, []);
  function renderSortHeader(column: WatchlistSortColumn, label: string) {
    const active = sort?.column === column;
    const direction = active ? sort.direction : null;
    const ariaSort = direction === 'asc' ? 'ascending' : direction === 'desc' ? 'descending' : 'none';
    return (
      <th className="text-right" aria-sort={ariaSort}>
        <button type="button" onClick={() => { dismissMenu(); onSort(column); }}
          className={cn('watchlist-sort', active && 'watchlist-sort--active')}>
          {label}
          <Icon name={direction === 'asc' ? 'chevronUp' : direction === 'desc' ? 'chevronDown' : 'sort'}
            size={11} className={active ? 'text-terminal-accent' : 'text-terminal-faint'} />
        </button>
      </th>
    );
  }
  if (items.length === 0) {
    return <EmptyState className="m-3" title="Watchlist Empty" description="Add an instrument to get started." icon="portfolio" />;
  }
  return (
    <>
      <div className="workstation-table-scroll watchlist-table-scroll" role="region" aria-label="Watchlist quotes" tabIndex={0}>
        <table className="workstation-table watchlist-table text-[13px]">
          <colgroup>
            <col />
            <col className="w-[22%]" />
            <col className="w-[17%]" />
            <col className="w-[13%]" />
            <col className="w-28" />
            <col className="w-10" />
          </colgroup>
          <thead>
            <tr className="select-none text-left">
              <th className="pl-4 pr-4">Symbol</th>
              {renderSortHeader('price', 'Last')}
              {renderSortHeader('change', '24Hr Change')}
              {renderSortHeader('changePct', '24Hr %')}
              <th className="w-28 text-center">Chart (24Hr)</th>
              <th className="w-10 pr-3 text-right"><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ item, key, quote }) => (
              <WatchlistRow key={key} rowKey={key} item={item} quote={quote}
                sparkData={sparklines?.get(key)} isRemoving={removing === key}
                open={menuKey === key} menuId={menuId} toggleMenu={toggleMenu} onRowClick={onRowClick} />
            ))}
          </tbody>
        </table>
      </div>
      <AnchoredPopover id={menuId} role="menu" aria-label="Instrument actions" open={menuRow !== null}
        anchorRef={menuOpener} initialFocus="[role='menuitem']" width={168} align="end"
        onDismiss={() => dismissMenu()}
        onBlur={(event) => {
          if (event.relatedTarget !== menuOpener.current && !event.currentTarget.contains(event.relatedTarget)) dismissMenu();
        }}
        onKeyDown={event => {
          if (event.key === 'Escape') {
            event.preventDefault(); event.stopPropagation(); dismissMenu(true); return;
          }
          if (event.key === 'Tab') { dismissMenu(true); return; }
          const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button'));
          const current = buttons.indexOf(document.activeElement as HTMLButtonElement);
          if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
            event.preventDefault();
            buttons[event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 : (current + (event.key === 'ArrowDown' ? 1 : buttons.length - 1)) % buttons.length]?.focus();
          }
        }}
      >
        <button type="button" role="menuitem" onClick={() => { dismissMenu(); if (menuRow) onRowClick?.(menuRow.item); }}
          className="watchlist-menu-item">
          <Icon name="chart" size={13} /> View Analysis
        </button>
        {onSuperView && <button type="button" role="menuitem"
          onClick={() => { dismissMenu(); if (menuRow) onSuperView(menuRow.item); }} className="watchlist-menu-item">
          <Icon name="chart" size={13} /> Open SuperView
        </button>}
        <button type="button" role="menuitem" disabled={Boolean(removing)}
          onClick={() => { dismissMenu(true); if (menuRow) onRemove(menuRow.item); }}
          className="watchlist-menu-item text-terminal-red">
          <Icon name="trash" size={13} /> Remove
        </button>
      </AnchoredPopover>
    </>
  );
}

const WatchlistRow = memo(function WatchlistRow({
  rowKey, item, quote, sparkData = [], isRemoving, open, menuId, toggleMenu, onRowClick,
}: {
  rowKey: string;
  item: WatchlistItem;
  quote?: Quote | null;
  sparkData?: number[];
  isRemoving: boolean;
  open: boolean;
  menuId: string;
  toggleMenu: (event: MouseEvent<HTMLButtonElement>, key: string) => void;
  onRowClick: WatchlistTableProps['onRowClick'];
}) {
  const description = item.name ?? item.display_name;
  const dayChange = quoteDayChange(quote);
  const dayChangePct = quoteDayChangePct(quote);
  return (
    <tr tabIndex={0} aria-label={`Open analysis for ${item.symbol}`}
      onKeyDown={(event) => {
        if (event.target !== event.currentTarget) return;
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onRowClick?.(item); }
      }}
      className="cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-terminal-accent"
      onClick={() => onRowClick?.(item)}
    >
      <td className="pl-4 pr-4">
        <div className="flex min-w-0 items-center gap-2">
          <span aria-hidden="true" className="inline-grid h-[22px] w-[22px] shrink-0 place-items-center rounded-full bg-terminal-surface2 text-2xs font-semibold text-terminal-muted">
            {item.symbol.charAt(0)}
          </span>
          <span className="font-semibold text-terminal-text">{item.symbol}</span>
          {description?.trim().toUpperCase() !== item.symbol.toUpperCase() &&
            <span className="truncate text-xs font-normal text-terminal-muted">{description}</span>}
        </div>
      </td>
      <td className="num pr-4 text-right text-terminal-text">
        {formatPrice(quote?.price)}
        <span className="ml-1.5 inline-block w-7 text-2xs font-normal text-terminal-muted">{quote?.currency}</span>
        {quote?.is_stale && <span className="ml-1 text-2xs text-terminal-amber">Stale</span>}
        {quote && quote.price === null && <span className="ml-1 text-2xs text-terminal-muted">Unavailable</span>}
      </td>
      <td className={cn('num pr-4 text-right font-medium', toneClass(dayChange))}>{formatSignedChange(dayChange)}</td>
      <td className={cn('num pr-4 text-right font-medium', toneClass(dayChangePct))}>{formatPercent(dayChangePct, 2, true)}</td>
      <td className="pr-4" onClick={(event) => event.stopPropagation()}>
        <div className="mx-auto h-[18px] w-20">
          <Sparkline values={sparkData} height={18} className="w-full"
            color={dayChangePct === null ? undefined : dayChangePct > 0 ? tokens.colors.green : dayChangePct < 0 ? tokens.colors.red : tokens.colors.muted} />
        </div>
      </td>
      <td className="pr-3 text-right" onClick={(event) => event.stopPropagation()}>
        <button type="button" onClick={(event) => toggleMenu(event, rowKey)}
          aria-label={`Actions for ${item.symbol}`} aria-haspopup="menu"
          aria-controls={open ? menuId : undefined} aria-expanded={open} disabled={isRemoving}
          className="inline-flex h-6 w-6 items-center justify-center rounded text-terminal-muted transition-colors hover:bg-terminal-hover hover:text-terminal-text aria-expanded:bg-terminal-surface2 aria-expanded:text-terminal-text">
          {isRemoving ? <span className="text-2xs">…</span> : <Icon name="more" size={16} />}
        </button>
      </td>
    </tr>
  );
});
