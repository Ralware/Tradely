import { parseTimestampToEpochSeconds } from '../components/charts/liveCandleUtils';
import type { Candle } from '../types/api';
import { sameDataset, type DatasetIdentity } from './datasetIdentity';
import { snapshotDatabase } from './snapshotDatabase';
import { snapshotStore, type PreparedSnapshot } from './snapshotStore';

export function backfillReplayCloseTimes(cached: Candle[], verified: readonly Candle[]): Candle[] {
  if (!cached.some(row => parseTimestampToEpochSeconds(row.expected_close_at) === null)) return cached;
  const map = new Map(verified.map(row => [parseTimestampToEpochSeconds(row.timestamp), row]));
  let changed = false;
  const candles = cached.map(row => {
    const time = parseTimestampToEpochSeconds(row.timestamp);
    const match = map.get(time);
    const close = parseTimestampToEpochSeconds(match?.expected_close_at);
    if (parseTimestampToEpochSeconds(row.expected_close_at) !== null || !match || time === null
      || close === null || close <= time || match.open !== row.open || match.high !== row.high
      || match.low !== row.low || match.close !== row.close || match.volume !== row.volume) return row;
    changed = true;
    return { ...row, expected_close_at: match.expected_close_at };
  });
  return changed ? candles : cached;
}

/** An in-place metadata upgrade of an existing prepared fingerprint. */
export async function upgradeReplaySnapshot(instrumentId: string, interval: string, identity: DatasetIdentity,
  verified: readonly Candle[], signal: AbortSignal) {
  const stored = await snapshotDatabase.get(instrumentId, interval).catch(() => undefined);
  if (signal.aborted) return;
  function upgrade(snapshot?: PreparedSnapshot): PreparedSnapshot | undefined {
    if (!snapshot || !sameDataset(snapshot.provenance, identity) || snapshot.interval !== interval
      || snapshot.provenance?.instrument_id !== instrumentId || !Array.isArray(snapshot.analysis?.candles)) return;
    const prior = snapshot.analysis.candles as Candle[];
    const candles = backfillReplayCloseTimes(prior, verified);
    if (candles !== prior) return { ...snapshot, analysis: { ...snapshot.analysis, candles } };
  }
  const memory = upgrade(snapshotStore.getSnapshot(instrumentId, interval));
  if (memory) snapshotStore.setSnapshot(instrumentId, interval, memory);
  const persisted = upgrade(stored?.payload);
  if (stored && persisted) await snapshotDatabase.put({ ...stored, payload: persisted });
}
