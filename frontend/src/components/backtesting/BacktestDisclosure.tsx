import { ChevronRight, type LucideIcon } from 'lucide-react';
import { Suspense, useState } from 'react';
import type { ReactNode } from 'react';

export function BacktestDisclosure({ label, icon: Icon, children }: {
  label: string; icon: LucideIcon; children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return <details
    onToggle={event => setOpen(event.currentTarget.open)}>
    <summary><ChevronRight aria-hidden="true" /><Icon aria-hidden="true" />{label}</summary>
    {open && <div>
      <Suspense fallback={<p role="status">Loading…</p>}>
        {children}
      </Suspense>
    </div>}
  </details>;
}
