import type { ReactNode } from 'react';
import { cn } from '../../utils/format';

export type BadgeTone = 'neutral' | 'positive' | 'negative' | 'warning' | 'accent' | 'violet';

const tones: Record<BadgeTone, string> = {
  neutral: 'text-terminal-muted',
  positive: 'text-terminal-green',
  negative: 'text-terminal-red',
  warning: 'text-terminal-amber',
  accent: 'text-terminal-accent',
  violet: 'text-terminal-violet',
};

interface BadgeProps {
  tone?: BadgeTone;
  children: ReactNode;
  className?: string;
  dot?: boolean;
  title?: string;
}

export function Badge({ tone = 'neutral', children, className, dot = false, title }: BadgeProps) {
  return (
    <span
      tabIndex={title ? 0 : undefined} data-tooltip={title}
      className={cn(
        'inline-flex items-center gap-1 rounded bg-terminal-surface2 px-1.5 py-0.5 text-xs font-medium leading-4',
        tones[tone],
        className,
      )}
    >
      {dot ? <span className="h-1 w-1 rounded-full bg-current" aria-hidden="true" /> : null}
      {children}
    </span>
  );
}
