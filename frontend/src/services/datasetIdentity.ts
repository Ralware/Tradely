export * from './datasetPolicy';
import { isDatasetIdentity, type DatasetIdentity } from './datasetPolicy';
import { apiRequest } from './api';

export const ANALYTICS_SCHEMA_VERSION = 5;

const pending = new Map<string, Promise<DatasetIdentity>>();

export function readDataset(instrumentId: string, interval: string, adjustmentMode?: string): Promise<DatasetIdentity> {
  const key = JSON.stringify([instrumentId, interval, adjustmentMode]);
  const current = pending.get(key);
  if (current) return current;
  const request = apiRequest<DatasetIdentity & { instrument_id: string; interval: string }>('/api/market/dataset', {
    query: { instrument_id: instrumentId, interval, adjustment_mode: adjustmentMode },
    timeoutMs: 8_000,
  }).then((value) => {
    if (!isDatasetIdentity(value) || value.instrument_id !== instrumentId || value.interval !== interval) {
      throw new Error('The server returned a mismatched market dataset identity.');
    }
    return value;
  }).finally(() => pending.delete(key));
  pending.set(key, request);
  return request;
}
