import { useEffect, useState } from 'react';
import { AnchoredPopover } from './AnchoredPopover';

/** One tooltip for the workspace and its portals. Controls keep their own accessible names. */
export function Tooltips() {
  const [anchor, show] = useState<{ element: HTMLElement; text: string } | null>(null);
  useEffect(() => {
    let timer = 0;
    let original = '';
    function restore() {
      if (target && original && target.title === '') target.title = original;
      original = '';
    }
    let target: HTMLElement | null = null;
    function hide() {
      window.clearTimeout(timer);
      restore();
      target = null;
      show(null);
    }
    function enter(event: PointerEvent | FocusEvent) {
      if ('pointerType' in event && event.pointerType === 'touch') return;
      const next = event.target instanceof Element ? event.target.closest<HTMLElement>('[data-tooltip],button[title],a[title],td[title],time[title],[role=img][title]') : null;
      if (next === target) return;
      hide();
      if (!next || next.matches('[aria-expanded=true]')) return;
      target = next;
      timer = window.setTimeout(() => {
        if (!next.isConnected || !next.matches(':hover,:focus-visible')) return;
        if (!next.dataset.tooltip && next.title) {
          original = next.title;
          next.title = '';
        }
        show({ element: next, text: next.dataset.tooltip || original });
      }, 450);
    }
    function leave(event: PointerEvent | FocusEvent) {
      if (target && (!(event.relatedTarget instanceof Node) || !target.contains(event.relatedTarget))) hide();
    }
    document.addEventListener('pointerover', enter);
    document.addEventListener('focusin', enter);
    document.addEventListener('pointerout', leave);
    document.addEventListener('focusout', leave);
    document.addEventListener('pointerdown', hide, true);
    document.addEventListener('keydown', hide, true);
    window.addEventListener('blur', hide);
    return () => {
      window.clearTimeout(timer);
      restore();
      document.removeEventListener('pointerover', enter);
      document.removeEventListener('focusin', enter);
      document.removeEventListener('pointerout', leave);
      document.removeEventListener('focusout', leave);
      document.removeEventListener('pointerdown', hide, true);
      document.removeEventListener('keydown', hide, true);
      window.removeEventListener('blur', hide);
    };
  }, []);
  return anchor && <AnchoredPopover role="tooltip" anchorElement={anchor.element} open interactive={false}
    align="center" gap={7} maxWidth={300} onDismiss={() => show(null)}>{anchor.text}</AnchoredPopover>;
}
