import { cn } from '../../utils/format';

export interface TabItem {
  id: string;
  label: string;
  count?: number;
}

export function Tabs({
  items,
  active,
  onChange,
  className,
}: {
  items: TabItem[];
  active: string;
  onChange: (id: string) => void;
  className?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label="Section"
      className={cn('flex flex-wrap items-center gap-1 border-b border-terminal-border pb-1', className)}
    >
      {items.map((item, index) => {
        const selected = item.id === active;
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            onKeyDown={event => {
              const targets: Record<string, number> = { ArrowRight: (index + 1) % items.length, ArrowLeft: (index + items.length - 1) % items.length, Home: 0, End: items.length - 1 };
              const target = targets[event.key];
              if (target === undefined) return;
              event.preventDefault();
              event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('button')[target]?.focus();
              onChange(items[target].id);
            }}
            onClick={() => onChange(item.id)}
            className={cn(
              'rounded-md px-2.5 py-1.5 text-xs transition-all duration-200',
              selected
                ? 'bg-terminal-accentSoft font-medium text-terminal-accent'
                : 'border-transparent text-terminal-muted hover:bg-terminal-hover hover:text-terminal-text',
            )}
          >
            {item.label}
            {typeof item.count === 'number' ? (
              <span className="num ml-1.5 text-2xs text-terminal-muted">{item.count}</span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
