import { describe, expect, it } from 'vitest';
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import type { DatasetIdentity } from './datasetIdentity';
import { freezeTimeline, initialReplay, isReplaySession, replayReducer } from './replayEngine';

const base = Date.UTC(2025, 10, 28, 14, 30) / 1000;
function bar(offset: number, length: number, close = 10): ReconciledCandle {
  return {
    time: base + offset, timestamp: new Date((base + offset) * 1000).toISOString(),
    expected_close_at: new Date((base + offset + length) * 1000).toISOString(),
    status: 'final', open: 10, high: Math.max(11, close), low: 9, close, volume: null,
  };
}
const basis: DatasetIdentity = { provider_id: 'test', provider_symbol: 'TEST', adjustment_mode: 'raw', session_policy: 'regular',
  aggregation_version: 'session-v1', dataset_revision: 4, action_basis_revision: 3, price_basis_status: 'verified' };

describe('completed-bar replay', () => {
  it('retains actual shortened closes, excludes unconfirmed and invalid rows, and freezes revisions', () => {
    const rows = [bar(0, 7200), bar(7200, 5400), { ...bar(12600, 3600), expected_close_at: 'invalid' },
      { ...bar(16200, 3600), status: 'forming' as const }, bar(86400, 7200)];
    const identity = { ...basis };
    const timeline = freezeTimeline(rows, identity);
    rows[0].close = 9999;
    identity.dataset_revision++;
    expect(timeline.count).toBe(3);
    expect(timeline.omitted).toBe(1);
    expect(timeline.indexAt((base + 7200) * 1000 - 1)).toBe(-1);
    expect(timeline.indexAt((base + 12600) * 1000)).toBe(1);
    expect(timeline.prefix(1).map(row => row.close)).toEqual([10, 10]);
    expect(timeline.identity.dataset_revision).toBe(4);
  });

  it('steps, plays, seeks, adapts speed, reaches the end, restarts and exits', () => {
    const timeline = freezeTimeline([bar(0, 60), bar(60, 60, 20), bar(120, 60, 30), bar(180, 60, 40)], basis);
    let state = replayReducer(initialReplay, { type: 'select', timeline });
    expect(replayReducer(state, { type: 'start', index: 4 })).toBe(state);
    state = replayReducer(state, { type: 'start', index: 1 });
    expect(state).toMatchObject({ phase: 'REPLAY_PAUSED', instant: (base + 120) * 1000, cursor: 1 });
    expect(replayReducer(state, { type: 'tick' })).toBe(state);
    state = replayReducer(state, { type: 'speed', speed: 10 });
    state = replayReducer(state, { type: 'toggle' });
    state = replayReducer(state, { type: 'tick' });
    expect(state).toMatchObject({ phase: 'REPLAY_PLAYING', cursor: 2, speed: 10 });
    state = replayReducer(state, { type: 'tick' });
    expect(state).toMatchObject({ phase: 'REPLAY_FINISHED', cursor: 3 });
    state = replayReducer(state, { type: 'step', direction: -1 });
    expect(state).toMatchObject({ phase: 'REPLAY_PAUSED', cursor: 2 });
    state = replayReducer(state, { type: 'restart' });
    expect(state).toMatchObject({ phase: 'REPLAY_PAUSED', cursor: 1 });
    expect(replayReducer(state, { type: 'exit' })).toEqual({ phase: 'LIVE', speed: 10 });
  });

  it('switches timeframe using only closes by the frozen clock', () => {
    const timeline = freezeTimeline([bar(0, 60), bar(60, 60), bar(120, 60), bar(180, 60)], basis);
    let state = replayReducer(initialReplay, { type: 'select', timeline });
    state = replayReducer(state, { type: 'start', index: 2 });
    if (!isReplaySession(state)) throw new Error('Expected a replay session');
    const higher = freezeTimeline([bar(0, 120), bar(120, 120, 50), bar(240, 120)], basis, state.ceiling);
    for (const invalid of [
      freezeTimeline([bar(0, 120)], { ...basis, provider_symbol: 'OTHER' }),
      freezeTimeline([bar(0, 120)], { ...basis, action_basis_revision: 999 }),
      freezeTimeline([bar(0, 120), bar(120, 240)], basis),
    ]) expect(replayReducer(state, { type: 'switch', timeline: invalid })).toBe(state);
    const next = replayReducer(state, { type: 'switch', timeline: higher });
    expect(next).toMatchObject({ phase: 'REPLAY_PAUSED', cursor: 0, instant: state.instant });
    expect(higher.prefix(0).map(row => row.close)).toEqual([10]);
    expect(higher.count).toBe(2);
  });
});

it('excludes malformed final bars and opens after the frozen clock', () => {
  const timeline = freezeTimeline([bar(0, 60), { ...bar(60, 60), low: 12 },
    { ...bar(120, 60), volume: Infinity }, bar(180, 60), bar(240, 60)], basis, (base + 240) * 1000);
  expect(timeline.count).toBe(2);
  expect(timeline.indexOfOpen(base + 180)).toBe(1);
  expect(timeline.indexOfOpen(base + 60)).toBe(-1);
  expect(timeline.indexOfOpen(base + 240)).toBe(-1);
});
