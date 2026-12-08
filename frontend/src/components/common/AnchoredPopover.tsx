import { useEffectEvent, useLayoutEffect, useRef, useState } from 'react';
import type { HTMLAttributes, RefObject } from 'react';
import { createPortal } from 'react-dom';
import { cn } from '../../utils/format';

type Alignment = 'start' | 'center' | 'end';

interface AnchoredPopoverProps extends HTMLAttributes<HTMLDivElement> {
  open: boolean;
  anchorRef?: RefObject<HTMLElement | null>;
  anchorElement?: HTMLElement | null;
  ref?: RefObject<HTMLDivElement | null>;
  align?: Alignment;
  preferAbove?: boolean;
  preferRight?: boolean;
  matchAnchorWidth?: boolean;
  minWidth?: number;
  width?: number;
  maxWidth?: number;
  maxHeight?: number;
  gap?: number;
  initialFocus?: string;
  onDismiss?: () => void;
  interactive?: boolean;
}

const edge = 8;

/** The native top layer keeps anchored surfaces above scroll panes and modal content. */
export function AnchoredPopover({
  open, anchorRef, anchorElement, ref, align = 'start', preferAbove = false, preferRight = false, matchAnchorWidth = false,
  minWidth = 0, width, maxWidth, maxHeight = 288, gap = 4, initialFocus,
  onDismiss, interactive = true, className, children, ...props
}: AnchoredPopoverProps) {
  const localRef = useRef<HTMLDivElement>(null);
  const surfaceRef = ref ?? localRef;
  const [container, setContainer] = useState<Element>(() => document.body);
  const dismiss = useEffectEvent(() => onDismiss?.());
  const dismissOnOutside = Boolean(onDismiss);

  useLayoutEffect(() => {
    const surface = surfaceRef.current;
    if (!surface) return;
    const anchor = anchorElement ?? anchorRef?.current;
    const nativePopover = typeof surface.showPopover === 'function';
    if (!open || !anchor) {
      if (nativePopover && surface.matches(':popover-open')) surface.hidePopover();
      return;
    }
    const dialog = anchor.closest('dialog');
    const portalTarget = dialog ?? document.body;
    if (portalTarget !== container) {
      setContainer(portalTarget);
      return;
    }

    function place() {
      if (!surface || !anchor?.isConnected) return;
      const viewport = window.visualViewport;
      const viewportLeft = viewport?.offsetLeft ?? 0;
      const viewportTop = viewport?.offsetTop ?? 0;
      const viewportWidth = viewport?.width ?? document.documentElement.clientWidth;
      const viewportHeight = viewport?.height ?? document.documentElement.clientHeight;
      const box = anchor.getBoundingClientRect();
      const availableWidth = Math.max(0, viewportWidth - edge * 2);
      const requestedWidth = width ?? (matchAnchorWidth ? box.width : undefined);
      surface.style.width = requestedWidth === undefined
        ? 'max-content' : `${Math.min(availableWidth, Math.max(requestedWidth, minWidth))}px`;
      surface.style.minWidth = `${Math.min(availableWidth, minWidth)}px`;
      surface.style.maxWidth = `${Math.min(availableWidth, maxWidth ?? availableWidth)}px`;

      const measuredWidth = surface.offsetWidth;
      const right = viewportLeft + viewportWidth - box.right - gap - edge;
      const left = box.left - viewportLeft - gap - edge;
      if (preferRight && Math.max(right, left) >= measuredWidth) {
        const opensRight = right >= measuredWidth;
        surface.style.maxHeight = `${Math.min(maxHeight, viewportHeight - edge * 2)}px`;
        const height = surface.offsetHeight;
        const y = box.top + (box.height - height) / 2;
        surface.style.left = `${opensRight ? box.right + gap : box.left - gap - measuredWidth}px`;
        surface.style.top = `${Math.max(viewportTop + edge, Math.min(y, viewportTop + viewportHeight - height - edge))}px`;
        surface.dataset.placement = opensRight ? 'right' : 'left';
        surface.style.setProperty('--popover-last-height', `${height}px`);
        return;
      }

      const idealHeight = Math.min(maxHeight, surface.scrollHeight + surface.offsetHeight - surface.clientHeight);
      const below = Math.max(0, viewportTop + viewportHeight - box.bottom - gap - edge);
      const above = Math.max(0, box.top - viewportTop - gap - edge);
      const opensAbove = preferAbove ? above >= idealHeight || above > below : below < idealHeight && above > below;
      const height = Math.min(maxHeight, opensAbove ? above : below);
      surface.style.maxHeight = `${height}px`;
      const x = align === 'center' ? box.left + (box.width - measuredWidth) / 2
        : align === 'end' ? box.right - measuredWidth : box.left;
      surface.style.left = `${Math.max(viewportLeft + edge, Math.min(x, viewportLeft + viewportWidth - measuredWidth - edge))}px`;
      const measuredHeight = surface.offsetHeight;
      const top = opensAbove ? box.top - gap - measuredHeight : box.bottom + gap;
      surface.style.top = `${Math.max(viewportTop + edge, Math.min(top, viewportTop + viewportHeight - measuredHeight - edge))}px`;
      surface.dataset.placement = opensAbove ? 'above' : 'below';
      surface.style.setProperty('--popover-last-height', `${measuredHeight}px`);
    }

    const opening = !nativePopover || !surface.matches(':popover-open');
    if (nativePopover && opening) surface.showPopover();
    place();
    if (initialFocus && opening) surface.querySelector<HTMLElement>(initialFocus)?.focus({ preventScroll: true });

    let frame = 0;
    function schedule(event?: Event) {
      if ((event?.target instanceof Node && surface?.contains(event.target)) || frame) return;
      frame = requestAnimationFrame(() => { frame = 0; place(); });
    }

    function outside(event: PointerEvent) {
      if (event.target instanceof Node && !anchor?.contains(event.target) && !surface?.contains(event.target)) dismiss();
    }

    function parentClosed() {
      if (!dialog?.open) {
        if (nativePopover && surface?.matches(':popover-open')) surface.hidePopover();
        dismiss();
      }
    }

    const resize = new ResizeObserver(() => schedule());
    resize.observe(anchor);
    resize.observe(surface);
    if (anchor.parentElement) resize.observe(anchor.parentElement);
    const intersection = dismissOnOutside ? new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) dismiss();
    }) : null;
    intersection?.observe(anchor);
    if (dismissOnOutside) document.addEventListener('pointerdown', outside);
    window.addEventListener('resize', schedule);
    window.addEventListener('scroll', schedule, { capture: true, passive: true });
    window.visualViewport?.addEventListener('resize', schedule);
    window.visualViewport?.addEventListener('scroll', schedule);
    dialog?.addEventListener('close', parentClosed);
    return () => {
      cancelAnimationFrame(frame);
      resize.disconnect();
      intersection?.disconnect();
      document.removeEventListener('pointerdown', outside);
      window.removeEventListener('resize', schedule);
      window.removeEventListener('scroll', schedule, true);
      window.visualViewport?.removeEventListener('resize', schedule);
      window.visualViewport?.removeEventListener('scroll', schedule);
      dialog?.removeEventListener('close', parentClosed);
    };
  }, [open, anchorRef, anchorElement, container, surfaceRef, align, preferAbove, preferRight, matchAnchorWidth, minWidth, width, maxWidth, maxHeight, gap, initialFocus, dismissOnOutside]);

  return createPortal(
    <div {...props} ref={surfaceRef} popover="manual" inert={!open}
      data-open={open} data-interactive={interactive} aria-hidden={!open || undefined} className={cn('anchored-popover', className)}>
      {children}
    </div>,
    container,
  );
}

/** Scroll the active option within its popup without moving the app's surrounding workspace. */
export function revealPopoverOption(surface: HTMLElement | null, option: HTMLElement | null) {
  if (!surface || !option) return;
  const bounds = surface.getBoundingClientRect();
  const item = option.getBoundingClientRect();
  if (item.top < bounds.top) surface.scrollTop += item.top - bounds.top;
  else if (item.bottom > bounds.bottom) surface.scrollTop += item.bottom - bounds.bottom;
}
