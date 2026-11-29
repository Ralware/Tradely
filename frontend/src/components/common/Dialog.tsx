import { useId, useLayoutEffect, useRef } from 'react';
import type { ReactNode } from 'react';
import { cn } from '../../utils/format';

export function Dialog({ title, children, onClose, busy = false, className }: {
  title: string; children: ReactNode; onClose: () => void; busy?: boolean; className?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useLayoutEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const dialog = ref.current!;
    dialog.showModal();
    return () => { dialog.close(); if (opener?.isConnected) opener.focus(); };
  }, []);
  return <dialog ref={ref} aria-labelledby={id} aria-busy={busy || undefined}
    onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}
    onClick={event => {
      const box = event.currentTarget.getBoundingClientRect();
      if (!busy && event.target === event.currentTarget && (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom)) onClose();
    }} className={cn('modal-panel w-[calc(100%-2rem)] max-w-md overflow-y-auto p-4', className)}>
    <h2 id={id} className="mb-3 text-sm font-semibold">{title}</h2>
    {children}
  </dialog>;
}
