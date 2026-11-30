import { useEffect, useId, useState } from 'react';
import { createPortal } from 'react-dom';

/** Shared tooltip surface for data-tooltip annotations, including dense table cells. */
export function TooltipLayer() {
  const id = useId();
  const [tip, setTip] = useState<{ text: string; x: number; y: number; above: boolean; container: Element } | null>(null);
  useEffect(() => {
    let target: HTMLElement | null = null;
    let previousDescription: string | null = null;
    function hide() {
      if (target) {
        if (previousDescription) target.setAttribute('aria-describedby', previousDescription);
        else target.removeAttribute('aria-describedby');
      }
      target = null;
      setTip(null);
    }
    function show(event: Event) {
      const next = event.target instanceof Element ? event.target.closest<HTMLElement>('[data-tooltip]') : null;
      if (next === target) return;
      hide();
      const text = next?.dataset.tooltip;
      if (!next || !text) return;
      target = next;
      previousDescription = next.getAttribute('aria-describedby');
      next.setAttribute('aria-describedby', [previousDescription, id].filter(Boolean).join(' '));
      const box = next.getBoundingClientRect();
      const width = Math.min(280, window.innerWidth - 16);
      const above = box.top > 100;
      setTip({
        text, x: Math.max(width / 2 + 8, Math.min(window.innerWidth - width / 2 - 8, box.left + box.width / 2)),
        y: above ? box.top - 6 : box.bottom + 6, above,
        container: next.closest('dialog[open]') ?? document.body,
      });
    }
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') hide(); };
    const leave = (event: PointerEvent) => { if (target && !(event.relatedTarget instanceof Node && target.contains(event.relatedTarget))) hide(); };
    document.addEventListener('pointerover', show);
    document.addEventListener('pointerout', leave);
    document.addEventListener('focusin', show);
    document.addEventListener('focusout', hide);
    document.addEventListener('keydown', escape);
    window.addEventListener('scroll', hide, true);
    window.addEventListener('resize', hide);
    return () => {
      hide();
      document.removeEventListener('pointerover', show);
      document.removeEventListener('pointerout', leave);
      document.removeEventListener('focusin', show);
      document.removeEventListener('focusout', hide);
      document.removeEventListener('keydown', escape);
      window.removeEventListener('scroll', hide, true);
      window.removeEventListener('resize', hide);
    };
  }, [id]);
  return tip ? createPortal(<div id={id} role="tooltip" className="pointer-events-none fixed z-[150] w-max max-w-[min(280px,calc(100vw-16px))] rounded-sm border border-terminal-borderStrong bg-terminal-panel px-2 py-1.5 text-2xs text-terminal-text"
    style={{ left: tip.x, top: tip.y, transform: `translate(-50%, ${tip.above ? '-100%' : '0'})` }}>{tip.text}</div>, tip.container) : null;
}
