import { useId, useLayoutEffect, useRef, useState } from 'react';
import { Dialog } from './Dialog';
import { Button } from './Button';
import { Icon } from './Icon';
import { cn } from '../../utils/format';

function dateKey(date: Date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}
function parseDate(value: string) {
  const parts = value.split('-').map(Number);
  return parts.length === 3 && parts.every(Number.isFinite) ? new Date(parts[0], parts[1] - 1, parts[2]) : new Date();
}

/** Local calendar dates deliberately avoid UTC conversion. */
export function DateField({ value, onChange, label, className }: {
  value: string; onChange: (value: string) => void; label: string; className?: string;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [focused, setFocused] = useState(() => parseDate(value));
  const grid = useRef<HTMLDivElement>(null);
  const focusDay = useRef(false);
  const year = focused.getFullYear();
  const month = focused.getMonth();
  const first = new Date(year, month, 1);
  const count = new Date(year, month + 1, 0).getDate();
  useLayoutEffect(() => {
    if (!focusDay.current) return;
    focusDay.current = false;
    if (open) grid.current?.querySelector<HTMLButtonElement>('[data-calendar-focused]')?.focus({ preventScroll: true });
  }, [focused, open]);

  function move(date: Date) { focusDay.current = true; setFocused(date); }
  function select(date: Date) { onChange(dateKey(date)); setOpen(false); }
  return <div className="min-w-0">
    <label htmlFor={id} className="field-label">{label}</label>
    <button id={id} type="button" aria-haspopup="dialog" aria-expanded={open} aria-label={`${label}: ${value || 'Choose date'}`} onClick={() => { setFocused(parseDate(value)); setOpen(true); }}
      className={cn('control flex items-center justify-between gap-3 num', className)}>
      <span>{value || 'Choose date'}</span><Icon name="calendar" size={13} />
    </button>
    <Dialog open={open} title={label} onClose={() => setOpen(false)} className="max-w-xs" initialFocus="[data-calendar-focused]">
      <div className="mb-3 flex items-center justify-between">
        <Button aria-label="Previous month" icon="chevronLeft" onClick={() => setFocused(new Date(year, month - 1, 1))} />
        <span className="text-xs font-semibold" aria-live="polite">{focused.toLocaleDateString('en', { month: 'long', year: 'numeric' })}</span>
        <Button aria-label="Next month" icon="chevronRight" onClick={() => setFocused(new Date(year, month + 1, 1))} />
      </div>
      <div className="mb-1 grid grid-cols-7 text-center text-2xs text-terminal-muted" aria-hidden="true">
        {['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'].map(day => <span key={day}>{day}</span>)}
      </div>
      <div ref={grid} role="group" aria-label="Choose calendar date" className="grid grid-cols-7 grid-rows-6 gap-1">
        {Array.from({ length: first.getDay() }, (_, index) => <span key={`blank-${index}`} />)}
        {Array.from({ length: count }, (_, index) => {
          const date = new Date(year, month, index + 1);
          const key = dateKey(date);
          return <button key={key} data-date={key} type="button" aria-label={date.toLocaleDateString('en', { dateStyle: 'full' })}
            aria-pressed={key === value} aria-current={key === dateKey(new Date()) ? 'date' : undefined}
            tabIndex={index + 1 === focused.getDate() ? 0 : -1} data-calendar-focused={index + 1 === focused.getDate() || undefined}
            className={cn('interaction-surface num h-8 rounded-control border border-transparent text-xs hover:bg-terminal-hover', key === value ? 'border-terminal-borderActive bg-terminal-selected text-terminal-accent' : 'text-terminal-text')}
            onClick={() => select(date)} onKeyDown={event => {
              const deltas: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7, Home: -date.getDay(), End: 6 - date.getDay() };
              if (event.key in deltas) { event.preventDefault(); move(new Date(year, month, index + 1 + deltas[event.key])); }
              if (event.key === 'PageUp' || event.key === 'PageDown') { event.preventDefault(); move(new Date(year, month + (event.key === 'PageUp' ? -1 : 1), 1)); }
            }}>{index + 1}</button>;
        })}
      </div>
      <div className="mt-3 flex justify-between gap-2 border-t border-terminal-border pt-3">
        <Button onClick={() => select(new Date())}>Today</Button><Button onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </Dialog>
  </div>;
}
