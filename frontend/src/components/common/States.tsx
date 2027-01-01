import { CircleCheck, Inbox, LoaderCircle, RefreshCw, TriangleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import { Button } from './Button';

export function LoadingPanel({ label = 'Loading...' }: { label?: string }) {
  return <p role="status" className="loading-panel"><LoaderCircle aria-hidden="true" />{label}</p>;
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <h3><Inbox aria-hidden="true" />{title}</h3>
      {description ? <p>{description}</p> : null}
      {action ? <div>{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
  title = 'Request Failed',
}: {
  message: string;
  onRetry?: () => void;
  title?: string;
}) {
  return (
    <div role="alert">
      <div>
        <div>
          <p><TriangleAlert aria-hidden="true" />{title}</p>
          <p>{message}</p>
        </div>
      </div>
      {onRetry ? <Button onClick={onRetry}><RefreshCw aria-hidden="true" />Retry</Button> : null}
    </div>
  );
}

export function Notice({
  tone = 'neutral',
  children,
}: {
  tone?: 'neutral' | 'warning' | 'negative' | 'positive';
  children: ReactNode;
}) {
  return (
    <div className="notice" data-tone={tone} role={tone === 'negative' ? 'alert' : 'status'}>
      {tone === 'positive' ? <CircleCheck aria-hidden="true" /> :
        tone === 'warning' || tone === 'negative' ? <TriangleAlert aria-hidden="true" /> : null}
      {children}
    </div>
  );
}
