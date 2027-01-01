import { createContext, useCallback, useContext, useId, useLayoutEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';

const ExitContext = createContext<(() => void) | null>(null);

/** Keep the outgoing settings surface inert until its native transition settles.
 * Replacing it with another tool takes precedence over playing the exit. */
export function DialogLayer<T extends string>({ active, children }: {
  active: T | null;
  children: (item: T) => ReactNode;
}) {
  const [last, setLast] = useState(active);
  const clear = useCallback(() => setLast(null), []);
  if (active && last !== active) setLast(active);
  const item = active ?? last;
  if (!item) return null;
  return <ExitContext.Provider value={active ? null : clear}>
    {children(item)}
  </ExitContext.Provider>;
}

export function Dialog({ title, children, onClose, open: requested = true, busy = false, initialFocus }: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  open?: boolean;
  busy?: boolean;
  initialFocus?: string;
}) {
  const exited = useContext(ExitContext);
  const open = requested && !exited;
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
      if (exited) {
        let disposed = false;
        const transitions = dialog.getAnimations?.().map(animation => animation.finished) ?? [];
        void Promise.allSettled(transitions).then(() => { if (!disposed) exited(); });
        return () => { disposed = true; };
      }
    }
  }, [open, initialFocus, exited]);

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
    }}>
    <h2 id={id} tabIndex={initialFocus === 'heading' ? -1 : undefined} data-dialog-heading>{title}</h2>
    {children}
  </dialog>, document.body);
}
