import { cn } from '../../utils/format';
import { compactTimeframe, type TimeframeOption } from '../../utils/timeframes';

export function TimeframeSelector({
  options,
  value,
  onChange,
  className,
}: {
  options: TimeframeOption[];
  value: string;
  onChange: (id: string) => void;
  className?: string;
}) {
  const hasSelectedOption = options.some((option) => option.id === value);
  return (
    <div
      role="tablist"
      aria-label="Timeframe"
      className={cn('flex flex-nowrap items-center gap-0.5 whitespace-nowrap', className)}
    >
      {options.map((option, index) => {
        const active = option.id === value;
        return (
          <button
            key={option.id}
            type="button"
            role="tab"
            aria-label={option.label}
            aria-selected={active}
            tabIndex={active || (!hasSelectedOption && index === 0) ? 0 : -1}
            onKeyDown={(event) => {
              const count = options.length;
              const targets: Record<string, number> = {
                ArrowRight: (index + 1) % count,
                ArrowLeft: (index + count - 1) % count,
                Home: 0,
                End: count - 1,
              };
              const target = targets[event.key];
              if (target === undefined) return;
              event.preventDefault();
              const tabs = event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('button');
              tabs?.[target]?.focus();
              onChange(options[target].id);
            }}
            onClick={() => onChange(option.id)}
            className={cn(
              'shrink-0 rounded-md px-2.5 py-1 text-xs transition-colors',
              active
                ? 'bg-terminal-selected font-medium text-white'
                : 'text-terminal-muted hover:bg-terminal-hover hover:text-terminal-text',
            )}
          >
            {compactTimeframe(option.id)}
          </button>
        );
      })}
    </div>
  );
}
