import { useId, useLayoutEffect, useRef, useState } from 'react';
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';
import { AnchoredPopover } from './AnchoredPopover';

const day = 86400000;
const iso = (value: number) => new Date(value).toISOString().slice(0, 10);
const monthLabel = new Intl.DateTimeFormat(undefined, { month: 'long', year: 'numeric', timeZone: 'UTC' });

export function DateField({ value, onChange, label, withTime = false }: {
  value: string; onChange: (value: string) => void; label: string; withTime?: boolean;
}) {
  const id = useId();
  const anchor = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const [cursor, move] = useState<number | null>(null);
  const selected = value.slice(0, 10);
  const now = new Date();
  const today = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  const current = new Date(cursor ?? today);
  const month = Date.UTC(current.getUTCFullYear(), current.getUTCMonth(), 1);
  const first = month - new Date(month).getUTCDay() * day;
  function open() {
    const time = Date.parse(selected);
    move(Number.isFinite(time) ? time : today);
  }
  function close() {
    move(null);
    anchor.current?.focus({ preventScroll: true });
  }
  function choose(time: number) {
    onChange(iso(time) + (withTime ? value.slice(10) || 'T00:00' : ''));
    close();
  }
  function shift(delta: number) {
    const next = Date.UTC(current.getUTCFullYear(), current.getUTCMonth() + delta, 1);
    const last = Date.UTC(current.getUTCFullYear(), current.getUTCMonth() + delta + 1, 0);
    move(Math.min(last, next + (current.getUTCDate() - 1) * day));
  }
  useLayoutEffect(() => {
    if (cursor == null) return;
    const frame = requestAnimationFrame(() => popup.current?.querySelector<HTMLElement>('[data-cursor=true]')?.focus());
    return () => cancelAnimationFrame(frame);
  }, [cursor]);
  const steps: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
  return <div className="date-control">
    <label>{!withTime && label}<input type={withTime ? 'datetime-local' : 'date'} value={value}
      aria-label={withTime ? label : undefined} onChange={event => onChange(event.target.value)}
      onKeyDown={e => { if (e.key === 'ArrowDown' && e.altKey) { e.preventDefault(); open(); } }} /></label>
    <button type="button" ref={anchor} className="date-trigger" aria-label={'Open calendar for ' + label}
      aria-expanded={cursor !== null} aria-controls={cursor !== null ? id : undefined} aria-haspopup="dialog"
      onClick={() => cursor === null ? open() : close()}><CalendarDays aria-hidden="true" /></button>
    {cursor !== null && <AnchoredPopover open id={id} role="dialog" aria-label={'Choose date for ' + label}
      anchorRef={anchor} ref={popup} align="end" width={270} maxHeight={338} onDismiss={() => move(null)}
      onBlur={e => { if (e.relatedTarget && e.relatedTarget !== anchor.current && !e.currentTarget.contains(e.relatedTarget)) move(null); }}
      onKeyDown={e => {
        if (e.key === 'Escape') close();
        else if (e.key in steps) move(cursor + steps[e.key] * day);
        else if (e.key === 'PageDown' || e.key === 'PageUp') shift(e.key === 'PageDown' ? 1 : -1);
        else return;
        e.preventDefault();
        e.stopPropagation();
      }}>
      <div className="date-picker">
        <header>
          <button type="button" aria-label="Previous month" onClick={() => shift(-1)}><ChevronLeft /></button>
          <strong aria-live="polite">{monthLabel.format(month)}</strong>
          <button type="button" aria-label="Next month" onClick={() => shift(1)}><ChevronRight /></button>
        </header>
        <div>{['Su','Mo','Tu','We','Th','Fr','Sa'].map(name => <small key={name}>{name}</small>)}
          {Array.from({ length: 42 }, (_, i) => {
            const time = first + i * day;
            return <button type="button" key={time} aria-label={iso(time)} aria-pressed={iso(time) === selected}
              data-cursor={time === cursor} tabIndex={time === cursor ? 0 : -1}
              data-outside={new Date(time).getUTCMonth() !== current.getUTCMonth()}
              onClick={() => choose(time)}>{new Date(time).getUTCDate()}</button>;
          })}
        </div>
        <button type="button" onClick={() => choose(today)}>Today</button>
      </div>
    </AnchoredPopover>}
  </div>;
}
