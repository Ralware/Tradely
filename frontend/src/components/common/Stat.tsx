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
    <div className={cn('min-w-0', surface && 'metric-surface', className)} {...rest}>
      <p className="metric-label">{label}</p>
      <p className={cn('metric-value num mt-1', tones[tone])}>{value}</p>
      {hint ? <p className="mt-1 text-2xs text-terminal-muted">{hint}</p> : null}
    </div>
  );
}

export function KeyValue({
  label,
  value,
  className,
}: {
  label: string;
  value: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn('flex items-baseline justify-between gap-3 py-1', className)}>
      <dt className="text-2xs text-terminal-muted">{label}</dt>
      <dd className="num text-right text-2xs font-medium text-terminal-text">{value}</dd>
    </div>
  );
}
