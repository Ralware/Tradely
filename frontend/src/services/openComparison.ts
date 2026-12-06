import { apiRequest } from './api';
import type { OpenComparison } from '../types/api';

const pending = new Map<string, Promise<OpenComparison>>();

export function readOpenComparison(instrumentId: string): Promise<OpenComparison> {
  const existing = pending.get(instrumentId);
  if (existing) return existing;
  const request = apiRequest<OpenComparison>(`/api/market/open-comparison/${encodeURIComponent(instrumentId)}`, {
    timeoutMs: 8_000,
  }).then((response) => {
    if (response.instrument_id !== instrumentId) throw new Error('Mismatched open comparison instrument.');
    return response;
  }).finally(() => pending.delete(instrumentId));
  pending.set(instrumentId, request);
  return request;
}
