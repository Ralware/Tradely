import { useId, useLayoutEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { cn } from '../../utils/format';
import { Icon } from './Icon';

interface SelectProps {
  label?: string;
  hint?: ReactNode;
  error?: string | null;
  wrapperClassName?: string;
  className?: string;
  id?: string;
  name?: string;
  value: string;
  placeholder?: string;
  menuMinWidth?: number;
  disabled?: boolean;
  'aria-label'?: string;
  options: Array<{ value: string; label: string; hint?: string; group?: string; disabled?: boolean }>;
  onChange: (event: { target: { value: string } }) => void;
}

export function Select({ label, hint, error, wrapperClassName, className, id, name, value, options, disabled,
  placeholder, menuMinWidth, onChange, ...rest }: SelectProps) {
  const uid = useId();
  const controlId = id ?? uid;
  const listId = `${controlId}-options`;
  const trigger = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [rect, setRect] = useState({ left: 0, top: 0, width: 0, maxHeight: 240 });
  const typed = useRef({ text: '', time: 0 });
  const selected = Math.max(0, options.findIndex(option => option.value === value));

  useLayoutEffect(() => {
    if (!open) return;
    const position = () => {
      const box = trigger.current!.getBoundingClientRect();
      const below = window.innerHeight - box.bottom - 12;
      const height = Math.min(240, options.length * 42 + 8);
      const above = below < height && box.top > below;
      const menuWidth = Math.min(window.innerWidth - 16, Math.max(box.width, menuMinWidth ?? 0));
      setRect({ left: Math.max(8, Math.min(box.left, window.innerWidth - menuWidth - 8)),
        top: above ? Math.max(8, box.top - height - 4) : box.bottom + 4, width: menuWidth,
        maxHeight: above ? Math.min(height, box.top - 12) : Math.min(height, below) });
    };
    const outside = (event: PointerEvent) => {
      if (!trigger.current?.contains(event.target as Node) && !list.current?.contains(event.target as Node)) setOpen(false);
    };
    position();
    window.addEventListener('resize', position);
    window.addEventListener('scroll', position, true);
    document.addEventListener('pointerdown', outside);
    return () => {
      window.removeEventListener('resize', position);
      window.removeEventListener('scroll', position, true);
      document.removeEventListener('pointerdown', outside);
    };
  }, [open, options.length, menuMinWidth]);
  useLayoutEffect(() => { if (open) document.getElementById(`${listId}-${active}`)?.scrollIntoView({ block: 'nearest' }); }, [open, active, listId]);

  function choose(index: number) {
    if (!options[index] || options[index].disabled) return;
    onChange({ target: { value: options[index].value } });
    setOpen(false);
    trigger.current?.focus();
  }

  return <div className={cn('min-w-0', wrapperClassName)}>
    {label ? <label htmlFor={controlId} className="mb-1 block text-2xs font-medium text-terminal-muted">{label}</label> : null}
    {name ? <input type="hidden" name={name} value={value} /> : null}
    <button ref={trigger} id={controlId} type="button" role="combobox" aria-expanded={open} aria-controls={open ? listId : undefined}
      aria-haspopup="listbox" aria-activedescendant={open ? `${listId}-${active}` : undefined}
      aria-label={rest['aria-label'] ?? label} aria-invalid={Boolean(error)} aria-describedby={error || hint ? `${controlId}-hint` : undefined}
      disabled={disabled} className={cn('control flex items-center justify-between gap-2 text-left', className)}
      onClick={() => { setActive(selected); setOpen(!open); }}
      onBlur={() => setOpen(false)}
      onKeyDown={event => {
        if (event.key === 'Tab') { setOpen(false); return; }
        if (event.key === 'Escape' && open) { event.preventDefault(); event.stopPropagation(); setOpen(false); return; }
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          if (open) choose(active); else { setActive(selected); setOpen(true); }
          return;
        }
        if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
          event.preventDefault();
          const start = open ? active : selected;
          setActive(event.key === 'Home' ? 0 : event.key === 'End' ? options.length - 1 : Math.max(0, Math.min(options.length - 1, start + (event.key === 'ArrowDown' ? 1 : -1))));
          setOpen(true);
        } else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey) {
          const now = Date.now();
          typed.current = { text: (now - typed.current.time < 600 ? typed.current.text : '') + event.key.toLowerCase(), time: now };
          const index = options.findIndex(option => option.label.toLowerCase().startsWith(typed.current.text));
          if (index >= 0) { setActive(index); setOpen(true); }
        }
      }}>
      <span className="truncate">{!value && placeholder ? placeholder : options[selected]?.label ?? value}</span><Icon name="chevronDown" size={12} />
    </button>
    {error || hint ? <p id={`${controlId}-hint`} role={error ? 'alert' : undefined} className={cn('mt-1 text-2xs', error ? 'text-terminal-red' : 'text-terminal-muted')}>{error || hint}</p> : null}
    {open && createPortal(<div ref={list} id={listId} role="listbox" aria-label={label ?? rest['aria-label']} className="floating-menu fixed z-[100] overflow-y-auto" style={rect} onMouseDown={event => event.preventDefault()}>
      {options.map((option, index) => <div key={option.value}>
        {option.group && options[index - 1]?.group !== option.group && <div aria-hidden="true" className="px-2 pt-1 text-2xs text-terminal-muted">{option.group}</div>}
        <div id={`${listId}-${index}`} role="option" aria-selected={option.value === value} aria-disabled={option.disabled}
          onPointerMove={() => setActive(index)} onClick={() => choose(index)}
          className={cn('flex min-h-8 cursor-pointer items-center justify-between gap-2 rounded-sm px-2 py-1.5',
            index === active && 'bg-terminal-hover', option.value === value && 'text-terminal-accent', option.disabled && 'opacity-50')}>
          {option.label}{option.hint && <span className="text-2xs text-terminal-muted">{option.hint}</span>}
          {option.value === value ? <Icon name="check" size={12} /> : null}
        </div>
      </div>)}
    </div>, trigger.current?.closest('dialog[open]') ?? document.body)}
  </div>;
}
