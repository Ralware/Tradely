import { apiRequest } from './api';
import type { BacktestJob, BacktestPreflight, BacktestRegistry, BacktestRequest, BacktestResult, BacktestTrade, Candle, ExperimentRecord, RegisteredDataset, StudyResult } from '../types/api';
import type { QueryParams } from './api';

export const backtestService = {
  registry(signal: AbortSignal) {
    return apiRequest<BacktestRegistry>('/api/backtests/strategies', { signal });
  },
  preflight(payload: BacktestRequest) {
    return apiRequest<BacktestPreflight>('/api/backtests/preflight', { method: 'POST', body: payload });
  },
  start(payload: BacktestRequest, signal: AbortSignal, requestId: string) {
    return apiRequest<BacktestJob>('/api/backtests/jobs', { method: 'POST', body: payload, signal, requestId });
  },
  startStudy(payload: Record<string, unknown>, signal: AbortSignal, requestId: string) {
    return apiRequest<BacktestJob<StudyResult>>('/api/backtests/studies', { method: 'POST', body: payload, signal, requestId });
  },
  registerDataset(payload: BacktestRequest, signal: AbortSignal, requestId: string) {
    return apiRequest<BacktestJob<RegisteredDataset>>('/api/backtests/research-datasets',
      { method: 'POST', body: payload, signal, requestId });
  },
  job<Result = BacktestResult>(id: string, signal: AbortSignal) {
    return apiRequest<BacktestJob<Result>>('/api/backtests/jobs/' + encodeURIComponent(id), { signal, timeoutMs: 8_000 });
  },
  active<Result>(kind: string, signal: AbortSignal) {
    return apiRequest<{ jobs: BacktestJob<Result>[] }>('/api/backtests/jobs', { signal, query: { kind } });
  },
  cancel(id: string) {
    return apiRequest<BacktestJob>('/api/backtests/jobs/' + encodeURIComponent(id), { method: 'DELETE' });
  },
  list(signal: AbortSignal, query?: QueryParams) {
    return apiRequest<{ items: ExperimentRecord[]; total: number }>(
      '/api/backtests/experiments', { signal, query },
    );
  },
  annotate(id: string, title: string, notes: string) {
    return apiRequest<ExperimentRecord>('/api/backtests/experiments/' + encodeURIComponent(id) + '/metadata',
      { method: 'POST', body: { title, notes } });
  },
  remove(id: string) {
    return apiRequest<null>('/api/backtests/experiments/' + encodeURIComponent(id), { method: 'DELETE' });
  },
  trades(id: string, query: QueryParams, signal: AbortSignal) {
    return apiRequest<{ trades: BacktestTrade[]; total: number; exit_reasons: string[] }>(
      '/api/backtests/experiments/' + encodeURIComponent(id) + '/trades',
      { query, signal },
    );
  },
  prices(id: string, anchor: string | undefined, signal: AbortSignal) {
    return apiRequest<{ candles: Candle[] }>('/api/backtests/experiments/' + encodeURIComponent(id) + '/prices',
      { query: { anchor }, signal });
  },
  reproduce(id: string, signal: AbortSignal) {
    return apiRequest<{ matches: boolean; differences: string[] }>(
      '/api/backtests/experiments/' + encodeURIComponent(id) + '/reproduce',
      { method: 'POST', signal, timeoutMs: 180_000 },
    );
  },
  reopen(id: string, signal: AbortSignal) {
    return apiRequest<BacktestResult>('/api/backtests/experiments/' + encodeURIComponent(id), { signal, query: { compact: true } });
  },
};
