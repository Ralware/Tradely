import { Suspense, useState } from 'react';
import type { ReactNode } from 'react';

export function BacktestDisclosure({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return <details className="backtest-disclosure panel-surface"
    onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer px-3 py-2.5 text-xs font-semibold">{label}</summary>
    {open && <div className="border-t border-terminal-border p-3">
      <Suspense fallback={<p role="status" className="text-xs text-terminal-muted">Loading…</p>}>
        {children}
      </Suspense>
    </div>}
  </details>;
}
