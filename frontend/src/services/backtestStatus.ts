import type { BacktestPreflight, BacktestResult } from '../types/api';

export function backtestResultStatus(
  result: Pick<BacktestResult, 'request_fingerprint' | 'local_series_revision'>,
  preflight: Pick<BacktestPreflight, 'request_fingerprint' | 'local_series_revision'> | undefined,
  state: { archived: boolean; running: boolean; cancelled: boolean; failed: boolean; validDraft: boolean },
): { title: string; detail?: string } {
  if (state.archived) return { title: 'Archived backtest result' };

  const title = 'Previous backtest result';
  if (state.running) return { title, detail: 'A simulation is running.' };
  if (state.cancelled) return { title, detail: 'The latest simulation was cancelled.' };
  if (state.failed) return { title, detail: 'The latest simulation failed.' };
  if (!result.request_fingerprint) return { title, detail: 'This result has no verified request fingerprint.' };
  if (!state.validDraft) return { title, detail: 'Configuration changed. Review the draft before running it.' };
  if (!preflight?.request_fingerprint) return { title, detail: 'Checking whether this result matches the draft.' };
  if (preflight.request_fingerprint !== result.request_fingerprint) {
    return { title, detail: 'Configuration changed since this run.' };
  }
  if (result.local_series_revision != null && preflight.local_series_revision > result.local_series_revision) {
    return { title, detail: 'The local historical series changed since this run.' };
  }
  return { title: 'Backtest result' };
}
