import { useId, useRef, useState } from 'react';
import { AnchoredPopover } from './AnchoredPopover';

const rgbPattern = /^#[0-9a-f]{6}$/i;
const channels = ['Red', 'Green', 'Blue'] as const;
const panelWidth = 216;

export function ColorSwatch({ label, value, onChange }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const rgb = rgbPattern.test(value) ? value : '#000000';
  const bytes = [1, 3, 5].map(start => parseInt(rgb.slice(start, start + 2), 16));

  return <>
    <button
      ref={button} type="button" aria-label={label + ' picker'} aria-expanded={open}
      aria-controls={open ? id : undefined}
      className="interaction-surface h-[27px] w-12 shrink-0 rounded border border-terminal-border bg-terminal-input p-1 hover:border-terminal-borderStrong"
      onClick={() => setOpen(value => !value)}
    >
      <span aria-hidden="true" className="block h-full w-full rounded-sm" style={{ backgroundColor: rgb }} />
    </button>
      <AnchoredPopover open={open} anchorRef={button} width={panelWidth} onDismiss={() => setOpen(false)}
        initialFocus="input" id={id} role="group" aria-label={label + ' RGB controls'} className="floating-menu p-2"
        onBlur={event => {
          if (!event.currentTarget.contains(event.relatedTarget) && event.relatedTarget !== button.current) setOpen(false);
        }}
        onKeyDown={event => {
          if (event.key !== 'Escape') return;
          event.preventDefault();
          event.stopPropagation();
          setOpen(false);
          button.current?.focus({ preventScroll: true });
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
      </AnchoredPopover>
  </>;
}
