import { useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from 'react';
import type { ReconciledCandle } from '../candleReconcile';
import { DrawingPrimitive, containsPoint, pointInPane, type DrawingSurface, type Point } from './DrawingPrimitive';
import {
  defaultStyle, drawingHistory, drawingsInScope, newDrawing, persistDrawings, readDrawings, requiredAnchors,
  type Anchor, type Drawing, type DrawingKind, type DrawingScope, type History,
} from './drawingStore';

export type DrawingTool = 'cursor' | 'crosshair' | 'select' | DrawingKind;
interface Drag {
  pointerId: number;
  point: Point;
  origin: Anchor;
  item: Drawing;
  handle?: number;
  draft?: Drawing;
}
interface ReplayRevision { at: number; id: string; item: Drawing | null }
interface ReplayHistory { past: ReplayRevision[][]; current: ReplayRevision[]; future: ReplayRevision[][] }
interface ReplayState { id?: string; history: ReplayHistory }
const noRevisions: ReplayHistory = { past: [], current: [], future: [] };
const empty: Drawing[] = [];

/** Reconstruct the drawing plan using only edits made at observed replay closes. */
export function replayDrawingsAt(revisions: readonly ReplayRevision[], asOf: number | undefined): Drawing[] {
  const state = new Map<string, ReplayRevision>();
  if (asOf === undefined) return [];
  for (const revision of revisions) {
    if (revision.at > asOf || (state.get(revision.id)?.at ?? -Infinity) > revision.at) continue;
    state.set(revision.id, revision);
  }
  return [...state.values()].flatMap(revision => revision.item ? [revision.item] : []);
}

function initialLive(): History {
  return { past: [], current: readDrawings(), future: [] };
}

export function useChartDrawings({
  surface, scope, candles, selecting, replayClose,
}: { surface: DrawingSurface | null; scope: DrawingScope; candles: readonly ReconciledCandle[]; selecting: boolean; replayClose?: number }) {
  const [live, dispatch] = useReducer(drawingHistory, undefined, initialLive);
  const [replay, setReplay] = useState<ReplayState>({ history: noRevisions });
  const [selected, select] = useState<string>();
  const [tool, setTool] = useState<DrawingTool>('crosshair');
  const [magnet, setMagnet] = useState(false);
  const [show, setShow] = useState(true);
  // TradingView always shows the drawing rail in the chart workspace.
  const [open, setOpen] = useState(true);
  const [review, setReview] = useState(false);
  const [storageError, setStorageError] = useState(false);
  const [context, setContext] = useState<{ x: number; y: number }>();
  const primitive = useRef<DrawingPrimitive | null>(null);
  const anchors = useRef<Anchor[]>([]);
  const drag = useRef<Drag | undefined>(undefined);
  const placement = useRef<{ pointerId: number; point: Point } | undefined>(undefined);
  const lastReplayClose = useRef<number | undefined>(undefined);
  const replayHistory = replay.id === scope.replayId ? replay.history : noRevisions;
  const records = useMemo(() => scope.replayId ? replayDrawingsAt(replayHistory.current, replayClose) : live.current,
    [scope.replayId, replayHistory, replayClose, live]);
  const available = useMemo(() => drawingsInScope(records, scope, replayClose), [records, scope, replayClose]);
  const displayed = show && !selecting ? available : empty;
  const chosen = available.find(item => item.id === selected);
  const canEdit = !selecting && Boolean(surface && scope.instrumentId && scope.basis && candles.length && (!scope.replayId || replayClose !== undefined));
  const incompatible = scope.replayId || !scope.basis ? empty
    : live.current.filter(item => item.instrumentId === scope.instrumentId && item.basis !== scope.basis);
  const updateStored = useRef(live.current);

  useEffect(() => {
    if (updateStored.current === live.current) return;
    updateStored.current = live.current;
    setStorageError(!persistDrawings(live.current));
  }, [live]);

  const cancelDraft = useCallback(() => {
    const id = placement.current?.pointerId ?? drag.current?.pointerId;
    if (id !== undefined) {
      const element = surface?.pane.getHTMLElement();
      if (element?.hasPointerCapture(id)) element.releasePointerCapture(id);
    }
    anchors.current = [];
    placement.current = undefined;
    drag.current = undefined;
    primitive.current?.setPreview();
    setContext(undefined);
  }, [surface]);

  useLayoutEffect(() => {
    cancelDraft();
    select(undefined);
    setTool(previous => previous === 'cursor' || previous === 'select' ? previous : 'crosshair');
  }, [scope, selecting, cancelDraft]);
  useLayoutEffect(() => {
    if (replayClose !== undefined && lastReplayClose.current !== undefined && replayClose < lastReplayClose.current) cancelDraft();
    lastReplayClose.current = replayClose;
  }, [cancelDraft, replayClose]);

  useLayoutEffect(() => {
    if (!surface) return;
    const instance = new DrawingPrimitive(surface);
    primitive.current = instance;
    surface.pane.attachPrimitive(instance);
    return () => {
      if (primitive.current === instance) primitive.current = null;
      try { surface.pane.detachPrimitive(instance); } catch { /* The chart lifecycle may have disposed the pane. */ }
    };
  }, [surface]);

  useLayoutEffect(() => { primitive.current?.set(displayed, candles, selected); }, [surface, displayed, candles, selected]);

  useLayoutEffect(() => {
    if (!surface || selecting) return;
    // Replay selection owns the chart crosshair while it is active.
    surface.chart.applyOptions({ crosshair: { vertLine: { visible: tool !== 'cursor' }, horzLine: { visible: tool !== 'cursor' } } });
  }, [surface, tool, selecting]);

  function save(next: Drawing | null, id: string) {
    if (!scope.replayId) {
      const drawings = next ? [...live.current.filter(item => item.id !== id), next] : live.current.filter(item => item.id !== id);
      dispatch({ type: 'replace', drawings });
      return;
    }
    if (replayClose === undefined) return;
    setReplay(previous => {
      const history = previous.id === scope.replayId ? previous.history : noRevisions;
      return { id: scope.replayId, history: { past: [...history.past.slice(-49), history.current], future: [],
        current: [...history.current, { id, item: next, at: replayClose }] } };
    });
  }

  function change(item: Drawing, fields: Partial<Drawing>) {
    const next = { ...item, ...fields, modifiedAt: Date.now(), observedAt: scope.replayId ? replayClose : undefined };
    save(next, next.id);
  }

  function choose(next: DrawingTool) {
    cancelDraft();
    if (!['cursor', 'crosshair', 'select'].includes(next)) select(undefined);
    setTool(next);
  }

  function deleteDrawing(id: string) {
    save(null, id);
    if (id === selected) select(undefined);
    setContext(undefined);
  }

  function duplicate(item: Drawing, keepOnLive = false) {
    const next = {
      ...newDrawing(item.kind, scope, item.anchors.map(anchor => ({ ...anchor })), Date.now(), replayClose),
      timeframe: item.timeframe, style: { ...item.style }, text: item.text, visible: true,
    };
    if (keepOnLive) {
      dispatch({ type: 'replace', drawings: [...live.current, { ...next, replayId: undefined, observedAt: undefined }] });
    } else {
      save(next, next.id);
      select(next.id);
    }
    setContext(undefined);
  }

  function moveHistory(direction: 'undo' | 'redo') {
    cancelDraft();
    select(undefined);
    if (!scope.replayId) dispatch({ type: direction });
    else setReplay(previous => {
      if (previous.id !== scope.replayId) return previous;
      const { current, future, past } = previous.history;
      const next = direction === 'undo' ? past.at(-1) : future[0];
      if (!next) return previous;
      return { ...previous, history: direction === 'undo'
        ? { current: next, past: past.slice(0, -1), future: [current, ...future] }
        : { current: next, past: [...past, current], future: future.slice(1) } };
    });
  }

  const assigning = tool !== 'cursor' && tool !== 'select' && tool !== 'crosshair';
  const binding = useRef({ assigning, tool, canEdit, magnet, selected, show, candles, scope, replayClose, choose, change, save, deleteDrawing, moveHistory });
  binding.current = { assigning, tool, canEdit, magnet, selected, show, candles, scope, replayClose, choose, change, save, deleteDrawing, moveHistory };

  useEffect(() => {
    if (!surface || !canEdit || !show) return;
    const element = surface.pane.getHTMLElement();
    if (!element) return;
    const paneSize = () => surface.chart.paneSize(surface.pane.paneIndex());
    const capture = (event: PointerEvent) => {
      event.preventDefault();
      event.stopPropagation();
      element.setPointerCapture(event.pointerId);
    };
    const consume = (event: PointerEvent) => { event.preventDefault(); event.stopPropagation(); };

    const onDown = (event: PointerEvent) => {
      if (event.button !== 0 || !event.isPrimary || drag.current || placement.current) return;
      const point = pointInPane(surface, event);
      const renderer = primitive.current;
      if (!point || !renderer || !containsPoint(point, paneSize())) return;
      setContext(undefined);
      const state = binding.current;
      if (state.assigning) {
        capture(event);
        placement.current = { pointerId: event.pointerId, point };
        return;
      }
      if (state.tool !== 'select') return;
      const hit = renderer.hit(point, paneSize());
      select(hit?.item.id);
      if (!hit) return; // Empty-chart drags remain the chart's native pan.
      capture(event);
      const origin = renderer.toAnchor(point, false)?.anchor;
      if (!hit.item.locked && origin) drag.current = { ...hit, origin, point, pointerId: event.pointerId };
      else if (element.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId);
    };

    const onMove = (event: PointerEvent) => {
      const point = pointInPane(surface, event);
      const renderer = primitive.current;
      if (!point || !renderer) return;
      const state = binding.current;
      const moving = drag.current;
      if (moving && moving.pointerId === event.pointerId) {
        consume(event);
        if (Math.hypot(point.x - moving.point.x, point.y - moving.point.y) < 4 && !moving.draft) return;
        const result = renderer.toAnchor(point, state.magnet, moving.item.id);
        if (!result) return;
        const { anchor, snapped } = result;
        const requested = anchor.time - moving.origin.time;
        const limit = state.candles.at(-1)?.time ?? Infinity;
        const start = state.candles[0]?.time ?? -Infinity;
        const anchorTimes = moving.item.anchors.map(anchor => anchor.time);
        const timeShift = Math.max(Math.min(0, start - Math.min(...anchorTimes)),
          Math.min(requested, Math.max(0, limit - Math.max(...anchorTimes))));
        const transform = (original: Anchor, index: number) => {
          if (moving.handle !== undefined) return moving.handle === index ? anchor : original;
          return { time: original.time + timeShift, price: original.price + anchor.price - moving.origin.price };
        };
        moving.draft = { ...moving.item, anchors: moving.item.anchors.map(transform) };
        renderer.setPreview(moving.draft, snapped ? anchor : undefined);
        return;
      }
      if (!state.assigning || !containsPoint(point, paneSize())) return;
      const result = renderer.toAnchor(point, state.magnet);
      if (!result) return;
      const id = state.tool as DrawingKind;
      const points = anchors.current.length ? [...anchors.current, result.anchor] : [result.anchor];
      const preview = { id: 'preview', kind: id, instrumentId: state.scope.instrumentId, timeframe: state.scope.timeframe,
        basis: state.scope.basis, anchors: points, style: defaultStyle(id, points), text: '', visible: true, locked: false,
        createdAt: 0, modifiedAt: 0, layer: 0 };
      renderer.setPreview(preview, result.snapped ? result.anchor : undefined);
    };

    const onUp = (event: PointerEvent) => {
      const moving = drag.current;
      const down = placement.current;
      const state = binding.current;
      if (moving?.pointerId === event.pointerId) {
        consume(event);
        cancelDraft();
        if (moving.draft) state.change(moving.item, { anchors: moving.draft.anchors });
        return;
      }
      if (down?.pointerId !== event.pointerId) return;
      consume(event);
      placement.current = undefined;
      if (element.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId);
      const point = pointInPane(surface, event);
      if (!point || !containsPoint(point, paneSize()) || Math.hypot(point.x - down.point.x, point.y - down.point.y) > 8) return;
      const result = primitive.current?.toAnchor(point, state.magnet);
      if (!result) return;
      anchors.current.push(result.anchor);
      const kind = state.tool as DrawingKind;
      if (anchors.current.length < requiredAnchors(kind)) return;
      const item = newDrawing(kind, state.scope, anchors.current, Date.now(), state.replayClose);
      state.save(item, item.id);
      state.choose('select');
      select(item.id);
    };

    const onContext = (event: MouseEvent) => {
      const point = pointInPane(surface, event);
      if (!point || !containsPoint(point, paneSize())) return;
      const hit = primitive.current?.hit(point, paneSize());
      if (!hit) return;
      event.preventDefault();
      event.stopPropagation();
      select(hit.item.id);
      setContext({ x: event.clientX, y: event.clientY });
    };

    const clearPreview = () => { if (!drag.current) primitive.current?.setPreview(); };
    const onCancel = (event: PointerEvent) => {
      if (event.pointerId === (placement.current?.pointerId ?? drag.current?.pointerId)) cancelDraft();
    };
    element.addEventListener('pointerdown', onDown, true);
    element.addEventListener('pointermove', onMove, true);
    element.addEventListener('pointerup', onUp, true);
    element.addEventListener('pointercancel', onCancel);
    element.addEventListener('pointerleave', clearPreview);
    element.addEventListener('contextmenu', onContext, true);
    return () => {
      element.removeEventListener('pointerdown', onDown, true);
      element.removeEventListener('pointermove', onMove, true);
      element.removeEventListener('pointerup', onUp, true);
      element.removeEventListener('pointercancel', onCancel);
      element.removeEventListener('pointerleave', clearPreview);
      element.removeEventListener('contextmenu', onContext, true);
      cancelDraft();
    };
  }, [surface, canEdit, show, cancelDraft]);

  useEffect(() => {
    function keydown(event: KeyboardEvent) {
      const target = event.target;
      if (!canEdit || event.defaultPrevented || event.altKey || (target instanceof Element
        && target.closest('dialog, input, textarea, select, [role=combobox], [contenteditable]')) || document.querySelector('dialog[open]')) return;
      if (event.key === 'Escape' && (context || document.querySelector('[aria-label="Drawing tools"] [aria-expanded=true]'))) return;
      const actions = binding.current;
      if (event.key === 'Escape' && (actions.assigning || actions.selected || context)) {
        event.preventDefault();
        actions.choose('crosshair');
        select(undefined);
      } else if (event.key === 'Delete' && actions.selected) {
        event.preventDefault();
        actions.deleteDrawing(actions.selected);
      } else if (open && (event.ctrlKey || event.metaKey) && ['z', 'y'].includes(event.key.toLowerCase())) {
        event.preventDefault();
        actions.moveHistory(event.key.toLowerCase() === 'y' || event.shiftKey ? 'redo' : 'undo');
      }
    }
    window.addEventListener('keydown', keydown, true);
    return () => window.removeEventListener('keydown', keydown, true);
  }, [canEdit, context, open]);

  const activeHistory = scope.replayId ? replayHistory : live;
  return { tool, choose, magnet, setMagnet, show, setShow, open, setOpen, review, setReview, context, setContext,
    chosen, select, change, duplicate, deleteDrawing, moveHistory, canEdit, canUndo: activeHistory.past.length > 0,
    canRedo: activeHistory.future.length > 0, available, displayed, incompatible, storageError, timeframe: scope.timeframe };
}

export type ChartDrawings = ReturnType<typeof useChartDrawings>;
