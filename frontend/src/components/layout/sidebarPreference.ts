const storageKey = 'tradely:sidebar-expanded:v1';

export function readSidebarExpanded(): boolean {
  try {
    return window.localStorage.getItem(storageKey) === 'true';
  } catch {
    return false;
  }
}

export function saveSidebarExpanded(expanded: boolean): void {
  try {
    window.localStorage.setItem(storageKey, String(expanded));
  } catch {
    // The active session can still use its preference when browser storage is unavailable.
  }
}
