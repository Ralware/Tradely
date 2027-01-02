import { useId, useLayoutEffect, useRef, useState, type ComponentProps } from 'react';
import { ChevronDown } from 'lucide-react';
import { AnchoredPopover, revealPopoverOption } from './AnchoredPopover';

type Props = ComponentProps<'select'>;

// Keep the browser's customizable picker where the whole menu can be themed.
// Other engines use a select-only combobox over the same controlled options.
export function ThemedSelect(props: Props) {
  if (typeof CSS === 'undefined' || (CSS.supports('appearance: base-select') && CSS.supports('selector(::picker(select))')))
    return <select {...props} />;
  return <Choice {...props} />;
}

function Choice({ id, title, disabled, ...props }: Props) {
  const input = useRef<HTMLSelectElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const list = useId();
  const [active, setActive] = useState<number | null>(null);
  const [label, setLabel] = useState('');
  const expanded = active !== null;
  const [items, setItems] = useState<Pick<HTMLOptionElement, 'text' | 'selected' | 'disabled'>[]>([]);
  const search = useRef({ text: '', at: 0 });
  const options = () => Array.from(input.current?.options ?? []);
  useLayoutEffect(() => {
    const selected = input.current?.selectedOptions[0]?.text ?? '';
    if (selected !== label) setLabel(selected);
  }, [label, props.value, props.children]);
  // Read options after React has committed the new children, including late catalogue responses.
  useLayoutEffect(() => {
    if (!expanded) return;
    const rows = options().map(({ text, selected, disabled }) => ({ text, selected, disabled }));
    setItems(rows);
    setActive(previous => {
      if (previous !== null && rows[previous] && !rows[previous].disabled) return previous;
      const first = rows.findIndex(row => !row.disabled);
      return first < 0 ? null : first;
    });
  }, [expanded, props.value, props.children]);
  useLayoutEffect(() => {
    if (active === null) return;
    const frame = requestAnimationFrame(() => revealPopoverOption(menu.current, document.getElementById(list + '-' + active)));
    return () => cancelAnimationFrame(frame);
  }, [active, list, items]);
  function commit(index: number) {
    const node = input.current;
    if (!node || !node.options[index] || node.options[index].disabled) return;
    node.selectedIndex = index;
    node.dispatchEvent(new Event('change', { bubbles: true }));
    setActive(null);
  }
  function open() {
    const rows = options();
    const index = rows.findIndex(option => option.selected && !option.disabled);
    const first = index < 0 ? rows.findIndex(option => !option.disabled) : index;
    if (first >= 0) setActive(first);
  }
  function navigate(e: React.KeyboardEvent) {
    const rows = options();
    if (e.key === 'Tab') { setActive(null); return; }
    if (e.key === 'Escape' && active === null) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    let next = active ?? input.current?.selectedIndex ?? 0;
    if (e.key === 'Escape') setActive(null);
    else if (e.key === 'Enter' || e.key === ' ') active === null ? open() : commit(active);
    else if (['Home', 'End', 'ArrowUp', 'ArrowDown'].includes(e.key)) {
      const step = ['End', 'ArrowUp'].includes(e.key) ? -1 : 1;
      if (e.key === 'Home') next = -1;
      if (e.key === 'End') next = rows.length;
      do { next += step; } while (rows[next]?.disabled);
      if (rows[next]) setActive(next);
      else if (active === null) open();
    } else if (e.key.length === 1) {
      const now = Date.now();
      const text = (now - search.current.at < 600 ? search.current.text : '') + e.key.toLowerCase();
      search.current = { text, at: now };
      const index = rows.findIndex(row => !row.disabled && row.text.toLowerCase().startsWith(text));
      if (index >= 0) setActive(index);
    } else return;
    e.preventDefault();
    e.stopPropagation();
  }
  return <>
    <select {...props} ref={input} disabled={disabled} hidden aria-hidden="true" aria-label={undefined} />
    <button ref={button} type="button" id={id} className="select-trigger" role="combobox" disabled={disabled}
      aria-expanded={active !== null} aria-controls={active === null ? undefined : list} aria-haspopup="listbox"
      aria-label={props['aria-label']} aria-invalid={props['aria-invalid']} aria-describedby={props['aria-describedby']}
      aria-activedescendant={active === null ? undefined : list + '-' + active} data-tooltip={title}
      onKeyDown={navigate} onBlur={() => setActive(null)} onClick={() => active === null ? open() : setActive(null)}>
      <span>{label}</span><ChevronDown aria-hidden="true" />
    </button>
    {active !== null && <AnchoredPopover open ref={menu} id={list} role="listbox" anchorRef={button}
      aria-label={props['aria-label'] ?? title ?? label} onDismiss={() => setActive(null)}
      minWidth={Math.max(button.current?.offsetWidth ?? 0, 120)} maxWidth={420}>
      {items.map((option, index) => <div role="option" key={index} id={list + '-' + index}
        aria-selected={option.selected} aria-disabled={option.disabled} data-active={index === active}
        onMouseDown={e => e.preventDefault()} onClick={() => commit(index)}>{option.text}</div>)}
    </AnchoredPopover>}
  </>;
}
