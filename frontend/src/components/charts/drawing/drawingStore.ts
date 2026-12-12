import type { DatasetIdentity } from '../../../services/datasetIdentity';

export const tools = {
  lines: [['trend', 'Trendline'], ['horizontal', 'Horizontal line'], ['horizontalRay', 'Horizontal ray'],
    ['vertical', 'Vertical line'], ['ray', 'Ray'], ['extended', 'Extended line'], ['channel', 'Parallel channel']],
  shapes: [['rectangle', 'Rectangle'], ['zone', 'Price zone'], ['highlight', 'Highlighted range']],
  notes: [['text', 'Text'], ['anchoredText', 'Anchored text'], ['priceLabel', 'Price label'], ['note', 'Chart note']],
  measures: [['priceRange', 'Price range'], ['dateRange', 'Date range'], ['priceDateRange', 'Price and date range'],
    ['percentage', 'Percentage change'], ['candleCount', 'Candle count'], ['elapsed', 'Elapsed time']],
  research: [['long', 'Long position'], ['short', 'Short position'], ['fixedProfile', 'Fixed-range volume profile']],
} as const;
export type DrawingKind = (typeof tools)[keyof typeof tools][number][0];
export const drawingLabels = Object.fromEntries(
  Object.values(tools).flat().map(([key, label]) => [key, label]),
) as Record<DrawingKind, string>;

export interface Anchor { time: number; price: number }
export interface DrawingStyle {
  color: string;
  width: 1 | 2 | 3 | 4;
  pattern: 'solid' | 'dash' | 'dot';
  opacity: number;
  extendLeft: boolean;
  extendRight: boolean;
}
export interface DrawingScope { instrumentId: string; timeframe: string; basis: string; replayId?: string }
export interface Drawing {
  id: string;
  kind: DrawingKind;
  instrumentId: string;
  timeframe: string | null;
  basis: string;
  replayId?: string;
  observedAt?: number;
  anchors: Anchor[];
  style: DrawingStyle;
  text: string;
  visible: boolean;
  locked: boolean;
  createdAt: number;
  modifiedAt: number;
  layer: number;
}

const storageKey = 'tradely.chart-drawings.v1';
export const drawingColors = ['#77aaf4', '#ffac64', '#e0c676', '#64cdb4', '#ee8194', '#c999ec', '#eff1f4'] as const;
const singleAnchor = new Set<DrawingKind>(['horizontal', 'horizontalRay', 'vertical', 'text', 'anchoredText', 'priceLabel', 'note']);
const tripleAnchor = new Set<DrawingKind>(['channel', 'long', 'short']);
export const requiredAnchors = (kind: DrawingKind) => singleAnchor.has(kind) ? 1 : tripleAnchor.has(kind) ? 3 : 2;
export function defaultStyle(kind: DrawingKind, anchors: readonly Anchor[] = []): DrawingStyle {
  const pointsLeft = kind === 'ray' && anchors.length >= 2 && anchors[0].time > anchors[1].time;
  return { color: drawingColors[0], width: 2, pattern: 'solid', opacity: 0.85, extendLeft: kind === 'extended' || pointsLeft,
    extendRight: kind === 'extended' || kind === 'horizontalRay' || kind === 'zone' || (kind === 'ray' && !pointsLeft) };
}

export function drawingBasis(identity: DatasetIdentity | undefined): string {
  if (!identity || identity.price_basis_status === 'pending') return '';
  return JSON.stringify([identity.provider_id, identity.provider_symbol, identity.adjustment_mode, identity.session_policy,
    identity.action_basis_revision, identity.price_basis_status]);
}

export function newDrawing(kind: DrawingKind, scope: DrawingScope, anchors: Anchor[], layer: number, observedAt?: number): Drawing {
  const now = Date.now();
  return { id: crypto.randomUUID(), kind, instrumentId: scope.instrumentId, timeframe: scope.timeframe, basis: scope.basis,
    replayId: scope.replayId, observedAt, anchors, style: defaultStyle(kind, anchors), text: '', visible: true, locked: false,
    createdAt: now, modifiedAt: now, layer };
}

function validDrawing(value: unknown): value is Drawing {
  if (!value || typeof value !== 'object') return false;
  const item = value as Partial<Drawing>;
  const style = item.style;
  return typeof item.id === 'string' && item.id.length > 0 && item.id.length < 160
    && typeof item.kind === 'string' && Object.hasOwn(drawingLabels, item.kind)
    && typeof item.instrumentId === 'string' && item.instrumentId.length > 0
    && (item.timeframe === null || (typeof item.timeframe === 'string' && item.timeframe.length > 0))
    && typeof item.basis === 'string' && Boolean(item.basis) && item.replayId === undefined && item.observedAt === undefined
    && typeof item.visible === 'boolean' && typeof item.locked === 'boolean'
    && typeof item.text === 'string' && item.text.length <= 280
    && [item.createdAt, item.modifiedAt, item.layer].every(Number.isSafeInteger)
    && Array.isArray(item.anchors) && item.anchors.length === requiredAnchors(item.kind)
    && item.anchors.every((anchor: Anchor) => anchor && Number.isSafeInteger(anchor.time) && Number.isFinite(anchor.price))
    && Boolean(style && /^#[0-9a-f]{6}$/i.test(style.color) && [1, 2, 3, 4].includes(style.width)
      && ['solid', 'dash', 'dot'].includes(style.pattern) && Number.isFinite(style.opacity) && style.opacity >= .1 && style.opacity <= 1
      && typeof style.extendLeft === 'boolean' && typeof style.extendRight === 'boolean');
}

export function decodeDrawings(raw: string | null): Drawing[] {
  if (!raw) return [];
  try {
    const value: unknown = JSON.parse(raw);
    if (!value || typeof value !== 'object' || !('version' in value) || value.version !== 1
      || !('items' in value) || !Array.isArray(value.items)) return [];
    const ids = new Set<string>();
    return value.items.slice(0, 2000).filter((item: unknown) => {
      if (!validDrawing(item) || ids.has(item.id)) return false;
      ids.add(item.id);
      return true;
    });
  } catch { return []; }
}

export function readDrawings(): Drawing[] {
  try { return decodeDrawings(localStorage.getItem(storageKey)); } catch { return []; }
}

export function persistDrawings(drawings: readonly Drawing[]): boolean {
  try {
    localStorage.setItem(storageKey, JSON.stringify({ version: 1, items: drawings.filter(item => !item.replayId) }));
    return true;
  } catch { return false; }
}

export function drawingsInScope(drawings: readonly Drawing[], scope: DrawingScope, replayClose?: number): Drawing[] {
  return drawings.filter(item => item.instrumentId === scope.instrumentId && item.basis === scope.basis
    && (!item.timeframe || item.timeframe === scope.timeframe) && item.replayId === scope.replayId
    && (!scope.replayId || (replayClose !== undefined && item.observedAt !== undefined
      && item.observedAt <= replayClose && item.anchors.every(anchor => anchor.time * 1000 <= replayClose))));
}

export function positionMetrics(kind: 'long' | 'short', entry: number, stop: number, target: number) {
  const sign = kind === 'long' ? 1 : -1;
  const risk = sign * (entry - stop);
  const reward = sign * (target - entry);
  if (!(risk > 0 && reward > 0)) return null;
  return { risk, reward, ratio: reward / risk, riskPercent: entry ? risk / Math.abs(entry) * 100 : null,
    rewardPercent: entry ? reward / Math.abs(entry) * 100 : null };
}

export interface History { past: Drawing[][]; current: Drawing[]; future: Drawing[][] }
export type HistoryAction = { type: 'replace'; drawings: Drawing[] } | { type: 'undo' | 'redo' };
export function drawingHistory(state: History, action: HistoryAction): History {
  if (action.type === 'replace') return { past: [...state.past.slice(-49), state.current], current: action.drawings, future: [] };
  if (action.type === 'undo') {
    const previous = state.past.at(-1);
    return previous ? { past: state.past.slice(0, -1), current: previous, future: [state.current, ...state.future] } : state;
  }
  const next = state.future[0];
  return next ? { past: [...state.past, state.current], current: next, future: state.future.slice(1) } : state;
}
