import { useId, useLayoutEffect, useRef, useState } from 'react';
import type { KeyboardEvent, ReactNode } from 'react';
import { cn } from '../../utils/format';
import { AnchoredPopover, revealPopoverOption } from './AnchoredPopover';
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
  placeholder, menuMinWidth, onChange, 'aria-label': ariaLabel }: SelectProps) {
  const uid = useId();
  const controlId = id ?? uid;
  const listId = `${controlId}-options`;
  const trigger = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const typed = useRef({ text: '', time: 0 });
  const selected = options.findIndex(option => option.value === value);
  const available = options.flatMap((option, index) => option.disabled ? [] : [index]);
  const first = available[0] ?? -1;
  const active = available.includes(activeIndex) ? activeIndex : first;
  const open = expanded && !disabled && options.length > 0;

  useLayoutEffect(() => {
    if (disabled || !options.length) setExpanded(false);
  }, [disabled, options.length]);

  useLayoutEffect(() => {
    if (open && active >= 0) revealPopoverOption(list.current, document.getElementById(`${listId}-${active}`));
  }, [open, active, listId]);

  function dismiss() {
    typed.current = { text: '', time: 0 };
    setExpanded(false);
  }

  function show() {
    setActiveIndex(available.includes(selected) ? selected : first);
    setExpanded(true);
  }

  function choose(index: number) {
    if (!open || !options[index] || options[index].disabled) return;
    onChange({ target: { value: options[index].value } });
    dismiss();
    trigger.current?.focus({ preventScroll: true });
  }

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key === 'Tab') { dismiss(); return; }
    if (event.key === 'Escape' && open) {
      event.preventDefault();
      event.stopPropagation();
      dismiss();
      return;
    }
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      if (open) choose(active); else show();
      return;
    }
    const last = available.length - 1;
    const position = available.indexOf(open ? active : selected);
    const keyboardPosition: Record<string, number> = {
      Home: 0,
      End: last,
      ArrowDown: Math.min(position + 1, last),
      ArrowUp: position < 0 ? last : Math.max(position - 1, 0),
    };
    if (Object.hasOwn(keyboardPosition, event.key)) {
      event.preventDefault();
      setActiveIndex(available[keyboardPosition[event.key]] ?? -1);
      setExpanded(true);
      return;
    }
    if (event.key.length !== 1 || event.ctrlKey || event.metaKey || event.altKey) return;
    const now = Date.now();
    const key = event.key.toLowerCase();
    const prefix = now - typed.current.time < 600 ? typed.current.text + key : key;
    const match = available.find(index => options[index].label.toLowerCase().startsWith(prefix));
    typed.current = { text: prefix, time: now };
    if (match !== undefined) {
      event.preventDefault();
      setActiveIndex(match);
      setExpanded(true);
    }
  }

  return <div className={cn('min-w-0', wrapperClassName)}>
    {label ? <label htmlFor={controlId} className="mb-1 block text-2xs font-medium text-terminal-muted">{label}</label> : null}
    {name ? <input type="hidden" name={name} value={value} /> : null}
    <button ref={trigger} id={controlId} type="button" role="combobox" aria-expanded={open}
      aria-controls={open ? listId : undefined} aria-haspopup="listbox"
      aria-activedescendant={open && active >= 0 ? `${listId}-${active}` : undefined}
      aria-label={ariaLabel ?? label} aria-invalid={Boolean(error)}
      aria-describedby={error || hint ? `${controlId}-hint` : undefined}
      disabled={disabled} className={cn('control flex items-center justify-between gap-2 text-left', className)}
      onClick={open ? dismiss : show} onBlur={dismiss} onKeyDown={onKeyDown}>
      <span className="truncate">{!value && placeholder ? placeholder : options[selected]?.label ?? value}</span>
      <Icon name="chevronDown" size={12} />
    </button>
    {error || hint ? <p id={`${controlId}-hint`} role={error ? 'alert' : undefined} className={cn('mt-1 text-2xs', error ? 'text-terminal-red' : 'text-terminal-muted')}>{error || hint}</p> : null}
    <AnchoredPopover open={open} anchorRef={trigger} ref={list} onDismiss={dismiss}
      matchAnchorWidth minWidth={menuMinWidth} maxHeight={240} id={listId} role="listbox"
      aria-label={label ?? ariaLabel} className="floating-menu" onMouseDown={event => event.preventDefault()}>
      {options.map((option, index) => <div key={option.value}>
        {option.group && options[index - 1]?.group !== option.group && <div aria-hidden="true" className="px-2 pt-1 text-2xs text-terminal-muted">{option.group}</div>}
        <div id={`${listId}-${index}`} role="option" aria-selected={option.value === value} aria-disabled={option.disabled}
          onPointerMove={() => { if (!option.disabled) setActiveIndex(index); }} onClick={() => choose(index)}
          className={cn('flex min-h-8 cursor-pointer items-center justify-between gap-2 rounded-sm px-2 py-1.5',
            index === active && 'bg-terminal-hover', option.value === value && 'text-terminal-accent', option.disabled && 'cursor-not-allowed opacity-50')}>
          {option.label}{option.hint ? <span className="text-2xs text-terminal-muted">{option.hint}</span> : null}
          {option.value === value ? <Icon name="check" size={12} /> : null}
        </div>
      </div>)}
    </AnchoredPopover>
  </div>;
}
