import { useId, useMemo, useRef, useState } from 'react';
import type { MouseEvent } from 'react';
import type { Quote, WatchlistItem } from '../../types/api';
import { cn, formatPercent, toneForNumber } from '../../utils/format';
import {
  buildWatchlistRows,
  sortWatchlistRows,
} from '../../utils/watchlistSort';
import type {
  WatchlistSort,
  WatchlistSortColumn,
} from '../../utils/watchlistSort';
import { Icon } from '../common/Icon';
import { AnchoredPopover } from '../common/AnchoredPopover';
import { EmptyState } from '../common/States';
import { Sparkline } from '../charts/Sparkline';
import { quoteDayChange, quoteDayChangePct } from '../../utils/quotes';

// ─── Types ───────────────────────────────────────────────────────────────────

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

// ─── Helpers ─────────────────────────────────────────────────────────────────

function toneClass(value: number | null | undefined): string {
  const tone = toneForNumber(value);
  if (tone === 'positive') return 'text-terminal-green';
  if (tone === 'negative') return 'text-terminal-red';
  return 'text-terminal-muted';
}

function formatPrice(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  if (value >= 1000) {
    return value.toLocaleString('en-US', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }
  if (value >= 1) {
    return value.toLocaleString('en-US', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 4,
    });
  }
  return value.toLocaleString('en-US', {
    minimumFractionDigits: 4,
    maximumFractionDigits: 6,
  });
}

function formatSignedChange(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  const prefix = value > 0 ? '+' : '';
  if (Math.abs(value) >= 1) {
    return (
      prefix +
      value.toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })
    );
  }
  return (
    prefix + value.toFixed(value === 0 ? 2 : Math.abs(value) < 0.01 ? 4 : 2)
  );
}

// ─── WatchlistTable ───────────────────────────────────────────────────────────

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

  function toggleMenu(event: MouseEvent<HTMLButtonElement>, key: string) {
    event.stopPropagation();
    menuOpener.current = event.currentTarget;
    setMenuKey((current) => current === key ? null : key);
  }

  function renderSortHeader(column: WatchlistSortColumn, label: string) {
    const active = sort?.column === column;
    const direction = active ? sort.direction : null;
    const ariaSort =
      direction === 'asc'
        ? 'ascending'
        : direction === 'desc'
          ? 'descending'
          : 'none';

    return (
      <th className="py-2.5 pr-4 text-right" aria-sort={ariaSort}>
        <button
          type="button"
          onClick={() => {
            dismissMenu();
            onSort(column);
          }}
          className={cn(
            'inline-flex items-center gap-1 rounded px-1 py-0.5 transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-terminal-accent',
            active ? 'text-terminal-text' : 'text-terminal-muted',
          )}
        >
          {label}
          <Icon
            name={direction === 'asc' ? 'chevronUp' : direction === 'desc' ? 'chevronDown' : 'sort'}
            size={11}
            className={active ? 'text-terminal-accent' : 'text-terminal-muted/60'}
          />
        </button>
      </th>
    );
  }

  if (items.length === 0) {
    return (
      <EmptyState
        className="m-3"
        title="Watchlist Empty"
        description="Add an instrument to get started."
        icon="portfolio"
      />
    );
  }

  return (
    <>
      <div className="workstation-table-scroll watchlist-table-scroll" role="region" aria-label="Watchlist quotes" tabIndex={0}>
        <table className="workstation-table watchlist-table text-xs">
          <colgroup>
            <col />
            <col className="w-[22%]" />
            <col className="w-[17%]" />
            <col className="w-[13%]" />
            <col className="w-32" />
            <col className="w-10" />
          </colgroup>
          <thead>
            <tr className="select-none border-b border-terminal-border text-left text-2xs font-medium text-terminal-muted">
              <th className="py-2.5 pl-3 pr-4">Symbol</th>
              {renderSortHeader('price', 'Last')}
              {renderSortHeader('change', '24Hr Change')}
              {renderSortHeader('changePct', '24Hr %')}
              <th className="w-32 py-2.5 pr-4 text-center">Chart (24Hr)</th>
              <th className="w-10 py-2.5 pr-3 text-right">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-terminal-borderSoft">
            {rows.map(({ item, key, quote }) => {
              const dayChange = quoteDayChange(quote);
              const dayChangePct = quoteDayChangePct(quote);
              const sparkData = sparklines?.get(key) ?? [];
              const isRemoving = removing === key;

              return (
                <tr
                  key={key}
                  tabIndex={0}
                  aria-label={`Open analysis for ${item.symbol}`}
                  onKeyDown={(event) => {
                    if (event.target !== event.currentTarget) return;
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault();
                      onRowClick?.(item);
                    }
                  }}
                  className="cursor-pointer transition-colors hover:bg-terminal-hover focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-terminal-accent"
                  onClick={() => onRowClick?.(item)}
                >
                  <td className="py-1.5 pl-3 pr-4">
                    <div className="font-semibold leading-tight tracking-tight text-terminal-text">
                      {item.symbol}
                    </div>
                    <p className="mt-0.5 truncate text-2xs leading-tight text-terminal-muted">
                      {item.name ?? item.display_name}
                    </p>
                  </td>

                  <td className="num whitespace-nowrap py-1.5 pr-4 text-right font-mono font-medium text-terminal-text">
                    {formatPrice(quote?.price)}
                    <span className="ml-1 inline-block w-7 text-2xs font-normal text-terminal-muted">{quote?.currency}</span>
                  </td>

                  <td
                    className={`num whitespace-nowrap py-1.5 pr-4 text-right font-mono font-medium ${toneClass(dayChange)}`}
                  >
                    {formatSignedChange(dayChange)}
                  </td>

                  <td
                    className={`num whitespace-nowrap py-1.5 pr-4 text-right font-mono font-medium ${toneClass(dayChangePct)}`}
                  >
                    {formatPercent(dayChangePct, 2, true)}
                  </td>

                  <td className="py-1.5 pr-4" onClick={(event) => event.stopPropagation()}>
                    <div className="mx-auto h-7 w-24">
                      <Sparkline
                        values={sparkData}
                        height={28}
                        className="w-full"
                        color={dayChangePct === null ? undefined : dayChangePct > 0 ? '#00C78A' : dayChangePct < 0 ? '#F04452' : '#A1A1AA'}
                      />
                    </div>
                  </td>

                  <td
                    className="py-1.5 pr-3 text-right"
                    onClick={(event) => event.stopPropagation()}
                  >
                    <button
                      type="button"
                      onClick={(event) => toggleMenu(event, key)}
                      aria-label={`Actions for ${item.symbol}`}
                      aria-haspopup="menu"
                      aria-controls={menuKey === key ? menuId : undefined}
                      aria-expanded={menuKey === key}
                      disabled={isRemoving}
                      className="inline-flex h-6 w-6 items-center justify-center rounded text-terminal-muted transition-colors hover:bg-terminal-hover hover:text-terminal-text"
                    >
                      {isRemoving ? (
                        <span className="text-2xs">…</span>
                      ) : (
                        <Icon name="more" size={16} />
                      )}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

          <AnchoredPopover
            id={menuId}
            role="menu"
            aria-label="Instrument actions"
            open={menuRow !== null}
            anchorRef={menuOpener}
            initialFocus="[role='menuitem']"
            width={168}
            align="end"
            onDismiss={() => dismissMenu()}
            onBlur={(event) => {
              if (event.relatedTarget !== menuOpener.current && !event.currentTarget.contains(event.relatedTarget)) dismissMenu();
            }}
            onKeyDown={event => {
              if (event.key === 'Escape') {
                event.preventDefault();
                event.stopPropagation();
                dismissMenu(true);
                return;
              }
              if (event.key === 'Tab') {
                dismissMenu(true);
                return;
              }
              const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button'));
              const current = buttons.indexOf(document.activeElement as HTMLButtonElement);
              if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
                event.preventDefault();
                buttons[event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 : (current + (event.key === 'ArrowDown' ? 1 : buttons.length - 1)) % buttons.length]?.focus();
              }
            }}
            className="py-1"
          >
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                dismissMenu();
                if (menuRow) onRowClick?.(menuRow.item);
              }}
              className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-xs text-terminal-text transition-colors hover:bg-terminal-hover"
            >
              <Icon name="chart" size={12} />
              View Analysis
            </button>
            {onSuperView && <button type="button" role="menuitem"
              onClick={() => {
                dismissMenu();
                if (menuRow) onSuperView(menuRow.item);
              }}
              className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-xs text-terminal-text hover:bg-terminal-hover">
              <Icon name="chart" size={12} /> Open SuperView
            </button>}
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                dismissMenu(true);
                if (menuRow) onRemove(menuRow.item);
              }}
              className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-xs text-terminal-red transition-colors hover:bg-terminal-hover"
            >
              <Icon name="trash" size={12} />
              Remove
            </button>
          </AnchoredPopover>
    </>
  );
}
