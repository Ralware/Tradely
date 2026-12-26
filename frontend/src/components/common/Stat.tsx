import type { HTMLAttributes, ReactNode } from 'react';
import { cn } from '../../utils/format';

export function Stat({
  label,
  value,
  hint,
  tone = 'neutral',
  surface = true,
  className,
  ...rest
}: HTMLAttributes<HTMLDivElement> & {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: 'neutral' | 'muted' | 'positive' | 'negative' | 'warning' | 'accent';
  surface?: boolean;
}) {
  const tones = {
    neutral: 'text-terminal-text',
    muted: 'text-terminal-muted',
    positive: 'text-terminal-green',
    negative: 'text-terminal-red',
    warning: 'text-terminal-amber',
    accent: 'text-terminal-accent',
  } as const;

  return (
    <div className={cn('min-w-0', surface && 'common-stat', className)} {...rest}>
      <p className="text-xs font-medium text-terminal-muted">{label}</p>
      <p className={cn('num mt-1 text-base font-semibold leading-6', tones[tone])}>{value}</p>
      {hint ? <p className="mt-0.5 text-xs text-terminal-muted">{hint}</p> : null}
    </div>
  );
}
