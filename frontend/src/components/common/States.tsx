import type { ReactNode } from 'react';
import { cn } from '../../utils/format';
import { Button } from './Button';
import { Icon } from './Icon';
import type { IconName } from './Icon';

export function Spinner({ className }: { className?: string }) {
  return <span className={cn('skeleton-block inline-block h-3 w-3 shrink-0', className)} role="presentation" />;
}

export function LoadingPanel({
  label = 'Loading',
  rows = 4,
  className,
}: {
  label?: string;
  rows?: number;
  className?: string;
}) {
  return (
    <div className={cn('common-state space-y-2', className)} role="status" aria-live="polite">
      <div className="flex items-center gap-2 text-xs text-terminal-muted">
        <Spinner />
        <span>{label}</span>
      </div>
      <div className="space-y-1.5">
        {Array.from({ length: rows }).map((_, index) => (
          <div key={index} className="skeleton-block h-3" style={{ width: `${88 - ((index * 13) % 40)}%` }} />
        ))}
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
  icon = 'info',
  className,
}: {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  icon?: IconName;
  className?: string;
}) {
  return (
    <div className={cn('common-state flex flex-col items-center justify-center gap-2 px-4 py-8 text-center', className)}>
      <Icon name={icon} size={16} className="text-terminal-faint" />
      <p className="text-[13px] font-medium text-terminal-muted">{title}</p>
      {description ? <p className="max-w-md text-xs leading-5 text-terminal-muted">{description}</p> : null}
      {action ? <div className="mt-1">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
  className,
  title = 'Request Failed',
}: {
  message: string;
  onRetry?: () => void;
  className?: string;
  title?: string;
}) {
  return (
    <div role="alert" className={cn('common-state flex flex-col items-center gap-3 px-4 py-8 text-center', className)}>
      <div className="flex max-w-md items-start gap-2">
        <Icon name="alert" size={14} className="mt-0.5 shrink-0 text-terminal-red" />
        <div className="min-w-0">
          <p className="text-[13px] font-medium text-terminal-text">{title}</p>
          <p className="mt-1 break-words text-xs leading-5 text-terminal-muted">{message}</p>
        </div>
      </div>
      {onRetry ? <Button icon="refresh" onClick={onRetry}>Retry</Button> : null}
    </div>
  );
}

export function Notice({
  tone = 'neutral',
  children,
  className,
}: {
  tone?: 'neutral' | 'warning' | 'negative' | 'positive';
  children: ReactNode;
  className?: string;
}) {
  const tones = {
    neutral: 'border-terminal-border text-terminal-muted',
    warning: 'border-terminal-warningBorder text-terminal-amber',
    negative: 'border-terminal-negativeBorder text-terminal-red',
    positive: 'border-terminal-positiveBorder text-terminal-green',
  } as const;
  return (
    <div role={tone === 'negative' ? 'alert' : 'status'}
      className={cn('rounded border bg-terminal-panel px-3 py-2 text-xs leading-5', tones[tone], className)}>
      {children}
    </div>
  );
}
