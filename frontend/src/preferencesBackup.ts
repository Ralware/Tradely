// Runs only on the standalone, same-origin browser backup page.
const keys = new Set([
  'tradely.backtest.experiments', 'tradely.backtest.presets', 'tradely.chart-drawings.v1',
  'tradely.backtest.drafts', 'tradely.backtest.lastStudy', 'tradely.backtest.configuration',
  'tradely.chart-alerts.v1', 'tradely.chart-studies.v1', 'tradely.superview.indicators.v1',
  'tradely.superview.v1', 'tradely:sidebar-expanded:v1', 'tradely.analytics.watchlist.v1',
  'tradely.analytics.watchlist.width', 'tradely.optional-intervals', 'tradely.range-overlays',
  'tradely.recent-symbols.v1', 'tradely:analytics-view:v1',
]);
const allowed = (key: string) => keys.has(key) || key.startsWith('tradely.superview.viewport.');
const status = document.querySelector<HTMLOutputElement>('#status')!;
const file = document.querySelector<HTMLInputElement>('#file')!;
const restore = document.querySelector<HTMLButtonElement>('#restore')!;
const limit = 32 * 1024 * 1024;

async function checksum(payload: string) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(payload));
  return Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
}

async function downloadBackup() {
  try {
    const entries = Object.keys(localStorage).filter(allowed).sort().map(key => [key, localStorage.getItem(key)]);
    const payload = JSON.stringify(entries);
    const contents = JSON.stringify({ version: 1, payload, checksum: await checksum(payload) });
    const blob = new Blob([contents], { type: 'application/json' });
    if (blob.size > limit) throw new Error();
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = 'tradely-browser.private.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    status.value = entries.length + ' settings included in download.';
  } catch {
    status.value = 'Could not read browser storage or create the backup.';
  }
}

document.querySelector('#save')?.addEventListener('click', () => { void downloadBackup(); });

let pending = new Map<string, string>();
file.onchange = async () => {
  restore.disabled = true;
  pending = new Map();
  const selected = file.files?.[0];
  if (!selected) return;
  try {
    if (selected.size > limit) throw new Error();
    const bundle = JSON.parse(await selected.text());
    if (bundle.version !== 1 || typeof bundle.payload !== 'string'
        || await checksum(bundle.payload) !== bundle.checksum) throw new Error();
    const entries: unknown = JSON.parse(bundle.payload);
    if (!Array.isArray(entries)) throw new Error();
    const next = new Map<string, string>();
    for (const pair of entries) {
      if (!Array.isArray(pair) || pair.length !== 2 || typeof pair[0] !== 'string'
          || !allowed(pair[0]) || typeof pair[1] !== 'string' || next.has(pair[0])) throw new Error();
      next.set(pair[0], pair[1]);
    }
    if (selected !== file.files?.[0]) return;
    pending = next;
    const missing = [...next.keys()].filter(key => localStorage.getItem(key) === null).length;
    status.value = missing + ' missing settings available. ' + (next.size - missing) + ' already present.';
    restore.disabled = missing === 0;
  } catch {
    if (selected === file.files?.[0]) status.value = 'Invalid backup or browser storage unavailable.';
  }
};

restore.onclick = () => {
  const inserted: string[] = [];
  restore.disabled = true;
  try {
    for (const [key, value] of pending) {
      if (localStorage.getItem(key) !== null) continue;
      localStorage.setItem(key, value);
      inserted.push(key);
    }
    status.value = inserted.length + ' settings restored. Reopen Tradely to use them.';
  } catch {
    status.value = 'Restore interrupted. Check available browser storage.';
    for (const key of inserted) if (localStorage.getItem(key) === pending.get(key)) localStorage.removeItem(key);
  }
};
