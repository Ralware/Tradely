import { useId, useLayoutEffect, useRef } from 'react';
import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { cn } from '../../utils/format';

export function Dialog({ title, children, onClose, open = true, busy = false, className, titleClassName, hiddenTitle, initialFocus }: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  open?: boolean;
  busy?: boolean;
  className?: string;
  titleClassName?: string;
  hiddenTitle?: boolean;
  initialFocus?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const backdropPress = useRef(false);
  const id = useId();
  useLayoutEffect(() => {
    const dialog = ref.current;
    return () => { if (dialog?.open) dialog.close(); };
  }, []);
  useLayoutEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.inert = false;
      dialog.showModal();
      if (initialFocus) dialog.querySelector<HTMLElement>(initialFocus === 'heading' ? '[data-dialog-heading]' : initialFocus)?.focus({ preventScroll: true });
    } else if (!open) {
      if (dialog.open) dialog.close();
      dialog.inert = true;
    }
  }, [open, initialFocus]);

  function onBackdrop(target: EventTarget, dialog: HTMLDialogElement, x: number, y: number) {
    if (target !== dialog) return false;
    const bounds = dialog.getBoundingClientRect();
    return x < bounds.left || x > bounds.right || y < bounds.top || y > bounds.bottom;
  }

  return createPortal(<dialog ref={ref} aria-labelledby={id} aria-busy={busy || undefined}
    onCancel={event => { event.preventDefault(); event.stopPropagation(); if (open && !busy) onClose(); }}
    onPointerDown={event => {
      backdropPress.current = onBackdrop(event.target, event.currentTarget, event.clientX, event.clientY);
    }}
    onClick={event => {
      if (open && !busy && backdropPress.current && onBackdrop(event.target, event.currentTarget, event.clientX, event.clientY)) onClose();
      backdropPress.current = false;
    }} className={cn('modal-panel dialog-motion w-[calc(100%-2rem)] max-w-md overflow-y-auto bg-terminal-elevated p-4', className)}>
    <h2 id={id} tabIndex={initialFocus === 'heading' ? -1 : undefined} data-dialog-heading
      className={hiddenTitle ? 'sr-only' : cn('mb-4 border-b border-terminal-border pb-3 text-base font-semibold', titleClassName)}>{title}</h2>
    {children}
  </dialog>, document.body);
}
