interface WatchlistView {
  instrumentId: string;
  overviewRange?: string;
  interval: string;
  days: number;
}

// Read the previous session key so upgrades restore the last selection.
const STORAGE_KEY = 'tradely:analytics-view:v1';
const defaults: WatchlistView = { instrumentId: '', interval: '1d', days: 3650 };

function readStorage(): WatchlistView {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    const legacy = stored === null ? window.sessionStorage.getItem(STORAGE_KEY) : null;
    const parsed = JSON.parse(stored ?? legacy ?? 'null');
    if (!parsed || typeof parsed !== 'object') return defaults;
    const view = {
      instrumentId: typeof parsed.instrumentId === 'string' ? parsed.instrumentId : '',
      overviewRange: typeof parsed.overviewRange === 'string' ? parsed.overviewRange : undefined,
      interval: typeof parsed.interval === 'string' ? parsed.interval : defaults.interval,
      days: Number.isFinite(parsed.days) && parsed.days > 0 ? parsed.days : defaults.days,
    };
    if (legacy !== null) {
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(view));
      } catch {
        // The previous session selection is still available in memory.
      }
    }
    return view;
  } catch {
    return defaults;
  }
}

let state = readStorage();

export const analyticsViewStore = {
  get: () => state,
  update(next: WatchlistView) {
    if (state.instrumentId === next.instrumentId && state.overviewRange === next.overviewRange
      && state.interval === next.interval && state.days === next.days) return;
    state = next;
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      // Keep the in-memory selection when browser storage is unavailable.
    }
  },
};
