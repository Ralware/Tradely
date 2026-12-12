import type { ChartDisplayType } from '../components/charts/chartDisplay';

type WorkspaceView = { instrumentId?: string; interval?: string; paneHeight?: number; grid?: boolean; timezone?: 'exchange' | 'utc'; chartType?: ChartDisplayType };
const key = 'tradely.superview.v1';

export function readSuperView(): WorkspaceView {
  try {
    return JSON.parse(localStorage.getItem(key) ?? '{}') as WorkspaceView;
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
