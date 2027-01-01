import type { ChartDisplayType } from '../components/charts/chartDisplay';

type WorkspaceView = { instrumentId?: string; interval?: string; paneHeight?: number; grid?: boolean; timezone?: 'exchange' | 'utc'; chartType?: ChartDisplayType };
const key = 'tradely.superview.v1';

export function readSuperView(): WorkspaceView {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(key) ?? '{}');
    if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
    const stored = value as Record<string, unknown>;
    const view: WorkspaceView = {};
    if (typeof stored.instrumentId === 'string') view.instrumentId = stored.instrumentId;
    if (typeof stored.interval === 'string') view.interval = stored.interval;
    if (typeof stored.paneHeight === 'number' && Number.isFinite(stored.paneHeight)) view.paneHeight = stored.paneHeight;
    if (typeof stored.grid === 'boolean') view.grid = stored.grid;
    if (stored.timezone === 'exchange' || stored.timezone === 'utc') view.timezone = stored.timezone;
    // The lazy chart page validates this ID against its display registry.
    if (typeof stored.chartType === 'string') view.chartType = stored.chartType as ChartDisplayType;
    return view;
  } catch {
    return {};
  }
}

export function saveSuperView(changes: WorkspaceView): void {
  try {
    localStorage.setItem(key, JSON.stringify({ ...readSuperView(), ...changes }));
  } catch {
    // Chart remains usable when storage is disabled.
  }
}
