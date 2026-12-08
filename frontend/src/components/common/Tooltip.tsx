import { useEffect, useId, useRef, useState } from 'react';
import { AnchoredPopover } from './AnchoredPopover';

function tooltipTarget(target: EventTarget | null) {
  return target instanceof Element ? target.closest<HTMLElement>('[data-tooltip]') : null;
}

/** Shared tooltip for compact controls and dense table cells. */
export function TooltipLayer() {
  const id = useId();
  const [tip, setTip] = useState<{ text: string; anchor: HTMLElement; right: boolean; shown: boolean } | null>(null);
  const clear = useRef<() => void>(() => {});

  useEffect(() => {
    let hovered: HTMLElement | null = null;
    let focused: HTMLElement | null = null;
    let described: HTMLElement | null = null;
    let text = '';
    const tooltipLabel = new MutationObserver(() => reconcile());

    function release() {
      tooltipLabel.disconnect();
      if (!described) return;
      const ids = described.getAttribute('aria-describedby')?.split(/\s+/).filter(token => token !== id) ?? [];
      if (ids.length) described.setAttribute('aria-describedby', ids.join(' '));
      else described.removeAttribute('aria-describedby');
      described = null;
    }

    function reconcile() {
      const anchor = hovered ?? focused;
      const next = anchor?.dataset.tooltip ?? '';
      if (described === anchor && text === next) return;
      release();
      text = next;
      if (!anchor || !next) {
        setTip(tip => tip?.shown ? { ...tip, shown: false } : tip);
        return;
      }
      described = anchor;
      anchor.setAttribute('aria-describedby', [anchor.getAttribute('aria-describedby'), id].filter(Boolean).join(' '));
      tooltipLabel.observe(anchor, { attributes: true, attributeFilter: ['data-tooltip'] });
      setTip({ text: next, anchor, right: anchor.dataset.tooltipSide === 'right', shown: true });
    }

    function onPointerOver(event: PointerEvent) {
      if (event.pointerType === 'touch') return;
      hovered = tooltipTarget(event.target);
      reconcile();
    }

    function onPointerOut(event: PointerEvent) {
      if (event.pointerType === 'touch' || hovered !== tooltipTarget(event.target)) return;
      hovered = tooltipTarget(event.relatedTarget);
      reconcile();
    }

    function onFocusIn(event: FocusEvent) { focused = tooltipTarget(event.target); reconcile(); }
    function onFocusOut(event: FocusEvent) { focused = tooltipTarget(event.relatedTarget); reconcile(); }
    function onScroll() { hovered = null; reconcile(); }
    clear.current = () => { hovered = null; focused = null; reconcile(); };
    function onEscape(event: KeyboardEvent) { if (event.key === 'Escape') clear.current(); }

    document.addEventListener('pointerover', onPointerOver);
    document.addEventListener('pointerout', onPointerOut);
    document.addEventListener('focusin', onFocusIn);
    document.addEventListener('focusout', onFocusOut);
    document.addEventListener('keydown', onEscape);
    window.addEventListener('scroll', onScroll, { capture: true, passive: true });
    return () => {
      release();
      document.removeEventListener('pointerover', onPointerOver);
      document.removeEventListener('pointerout', onPointerOut);
      document.removeEventListener('focusin', onFocusIn);
      document.removeEventListener('focusout', onFocusOut);
      document.removeEventListener('keydown', onEscape);
      window.removeEventListener('scroll', onScroll, true);
    };
  }, [id]);

  return <AnchoredPopover id={id} role="tooltip" open={Boolean(tip?.shown)} anchorElement={tip?.anchor}
    align="center" preferAbove preferRight={tip?.right} gap={6} maxWidth={280} interactive={false} onDismiss={() => clear.current()}
    className="rounded-sm border border-terminal-borderStrong bg-terminal-panel px-2 py-1.5 text-2xs text-terminal-text">
    {tip?.text}
  </AnchoredPopover>;
}
