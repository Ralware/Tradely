import type { ReactNode } from 'react';
import { cn } from '../../utils/format';

export type BadgeTone = 'neutral' | 'positive' | 'negative' | 'warning' | 'accent' | 'violet';

const tones: Record<BadgeTone, string> = {
  neutral: 'border-terminal-border text-terminal-muted',
  positive: 'border-terminal-positiveBorder text-terminal-green',
  negative: 'border-terminal-negativeBorder text-terminal-red',
  warning: 'border-terminal-warningBorder text-terminal-amber',
  accent: 'border-terminal-borderActive text-terminal-accent',
  violet: 'border-terminal-violetBorder text-terminal-violet',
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
        'inline-flex items-center gap-1 rounded-control border bg-terminal-surface px-1.5 text-2xs font-medium leading-4',
        tones[tone],
        className,
      )}
    >
      {dot ? <span className="h-1 w-1 rounded-full bg-current" aria-hidden="true" /> : null}
      {children}
    </span>
  );
}
