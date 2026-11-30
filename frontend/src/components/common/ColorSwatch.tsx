import { useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

const rgbPattern = /^#[0-9a-f]{6}$/i;
const channels = ['Red', 'Green', 'Blue'] as const;
const panelWidth = 216;
const panelHeight = 158;

export function ColorSwatch({ label, value, onChange }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({ left: 0, top: 0 });
  const rgb = rgbPattern.test(value) ? value : '#000000';
  const bytes = [1, 3, 5].map(start => parseInt(rgb.slice(start, start + 2), 16));

  useLayoutEffect(() => {
    if (!open) return;
    function place() {
      const box = button.current?.getBoundingClientRect();
      if (!box) return;
      setPosition({
        left: Math.max(8, Math.min(box.left, window.innerWidth - panelWidth - 8)),
        top: box.bottom + panelHeight + 8 <= window.innerHeight
          ? box.bottom + 4
          : Math.max(8, box.top - panelHeight - 4),
      });
    }
    function dismiss(event: PointerEvent) {
      if (event.target instanceof Node
        && !button.current?.contains(event.target) && !panel.current?.contains(event.target)) setOpen(false);
    }
    place();
    panel.current?.querySelector('input')?.focus();
    document.addEventListener('pointerdown', dismiss);
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    return () => {
      document.removeEventListener('pointerdown', dismiss);
      window.removeEventListener('resize', place);
      window.removeEventListener('scroll', place, true);
    };
  }, [open]);

  return <>
    <button
      ref={button} type="button" aria-label={label + ' picker'} aria-expanded={open}
      aria-controls={open ? id : undefined}
      className="h-[27px] w-12 shrink-0 rounded border border-terminal-border bg-terminal-input p-1 hover:border-terminal-borderStrong"
      onClick={() => setOpen(value => !value)}
    >
      <span aria-hidden="true" className="block h-full w-full rounded-sm" style={{ backgroundColor: rgb }} />
    </button>
    {open && createPortal(
      <div ref={panel} id={id} role="group" aria-label={label + ' RGB controls'}
        className="floating-menu fixed z-[110] p-2"
        style={{ ...position, width: panelWidth }}
        onBlur={event => {
          if (!event.currentTarget.contains(event.relatedTarget) && event.relatedTarget !== button.current) setOpen(false);
        }}
        onKeyDown={event => {
          if (event.key !== 'Escape') return;
          event.preventDefault();
          event.stopPropagation();
          setOpen(false);
          button.current?.focus();
        }}>
        {channels.map((channel, index) => (
          <label key={channel} className="mb-2 grid grid-cols-[2.5rem_1fr_1.75rem] items-center gap-2">
            <span>{channel}</span>
            <input type="range" className="color-slider" min={0} max={255} value={bytes[index]}
              onChange={event => {
                const next = [...bytes];
                next[index] = event.currentTarget.valueAsNumber;
                onChange('#' + next.map(number => number.toString(16).padStart(2, '0')).join(''));
              }}
            />
            <span aria-hidden="true" className="text-right tabular-nums">{bytes[index]}</span>
          </label>
        ))}
        <div aria-hidden="true" className="h-5 rounded border border-terminal-border" style={{ backgroundColor: rgb }} />
      </div>,
      button.current?.closest('dialog[open]') ?? document.body,
    )}
  </>;
}
