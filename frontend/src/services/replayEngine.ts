import { parseTimestampToEpochSeconds } from '../components/charts/liveCandleUtils';
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import { samePriceBasis, type DatasetIdentity } from './datasetPolicy';

export type ReplayPhase = 'LIVE' | 'SELECTING_START' | 'REPLAY_PAUSED' | 'REPLAY_PLAYING' | 'REPLAY_FINISHED';
export const replaySpeeds = [.25, .5, 1, 2, 5, 10] as const;
export type ReplaySpeed = typeof replaySpeeds[number];

export function inspectReplayHistory(candles: readonly ReconciledCandle[], ceiling = Infinity) {
  const rows: ReconciledCandle[] = [];
  const closeTimes: number[] = [];
  let missingClose = 0;
  let invalidTimestamp = 0;
  let rejected = 0;
  let unconfirmed = 0;
  for (const candle of candles) {
    if (candle.status !== 'final') { rejected++; unconfirmed++; continue; }
    if (!candle.expected_close_at) { missingClose++; rejected++; continue; }
    const close = Date.parse(candle.expected_close_at);
    if (![candle.open, candle.high, candle.low, candle.close].every(Number.isFinite)
      || candle.low > Math.min(candle.open, candle.close) || candle.high < Math.max(candle.open, candle.close)
      || (candle.volume !== null && (!Number.isFinite(candle.volume) || candle.volume < 0))) {
      rejected++;
      continue;
    }
    if (parseTimestampToEpochSeconds(candle.timestamp) !== candle.time
      || parseTimestampToEpochSeconds(candle.expected_close_at) === null || !Number.isFinite(close)
      || close <= candle.time * 1000 || close > ceiling || (closeTimes.length > 0
        && (candle.time * 1000 < closeTimes.at(-1)! || close <= closeTimes.at(-1)!))) {
      invalidTimestamp++;
      rejected++;
      continue;
    }
    rows.push(candle);
    closeTimes.push(close);
  }
  return { rows, closeTimes, rejected, unconfirmed, missingClose, invalidTimestamp };
}

export function freezeTimeline(candles: readonly ReconciledCandle[], identity: DatasetIdentity, ceiling = Infinity) {
  const { rows: eligible, closeTimes, rejected, unconfirmed } = inspectReplayHistory(candles, ceiling);
  const rows = eligible.map(candle => Object.freeze({ ...candle }));
  function indexAt(instant: number): number {
    let left = 0;
    let right = closeTimes.length;
    while (left < right) {
      const middle = (left + right) >>> 1;
      if (closeTimes[middle] <= instant) left = middle + 1;
      else right = middle;
    }
    return left - 1;
  }
  return Object.freeze({
    identity: Object.freeze({ ...identity }), count: rows.length,
    omitted: rejected - unconfirmed,
    closeAt: (index: number) => closeTimes[index],
    openAt: (index: number) => rows[index]?.time,
    indexAt,
    prefix: (index: number): ReconciledCandle[] => index < 0 ? [] : rows.slice(0, index + 1),
    indexOfOpen: (open: number) => {
      const index = indexAt(open * 1000) + 1;
      if (rows[index]?.time === open) return index;
      return -1;
    },
  });
}

export type Timeline = ReturnType<typeof freezeTimeline>;

type ReplayInactive = { phase: 'LIVE'; speed: ReplaySpeed };
type ReplaySelecting = { phase: 'SELECTING_START'; speed: ReplaySpeed; timeline: Timeline };
export type ReplaySession = {
  phase: 'REPLAY_PAUSED' | 'REPLAY_PLAYING' | 'REPLAY_FINISHED';
  timeline: Timeline;
  start: number;
  cursor: number;
  instant: number;
  startInstant: number;
  speed: ReplaySpeed;
  ceiling: number;
};
export type ReplayState = ReplayInactive | ReplaySelecting | ReplaySession;
export const initialReplay: ReplayState = { phase: 'LIVE', speed: 1 };
export type ReplayAction = { type: 'select'; timeline: Timeline } | { type: 'start'; index: number }
  | { type: 'exit' | 'toggle' | 'pause' | 'tick' | 'restart' }
  | { type: 'step'; direction: 1 | -1 }
  | { type: 'speed'; speed: ReplaySpeed }
  | { type: 'switch'; timeline: Timeline };

export function isReplaySession(state: ReplayState): state is ReplaySession {
  return 'cursor' in state;
}

export function replayReducer(state: ReplayState, action: ReplayAction): ReplayState {
  if (action.type === 'exit') return { phase: 'LIVE', speed: state.speed };
  if (action.type === 'speed') return { ...state, speed: action.speed };
  if (action.type === 'select' && state.phase === 'LIVE' && action.timeline.count) {
    return { phase: 'SELECTING_START', speed: state.speed, timeline: action.timeline };
  }
  if (state.phase === 'SELECTING_START' && action.type === 'start'
    && Number.isInteger(action.index) && action.index >= 0 && action.index < state.timeline.count) {
    return { ...state, phase: 'REPLAY_PAUSED', start: action.index, cursor: action.index,
      instant: state.timeline.closeAt(action.index), startInstant: state.timeline.closeAt(action.index),
      ceiling: state.timeline.closeAt(state.timeline.count - 1) };
  }
  if (!isReplaySession(state)) return state;

  switch (action.type) {
    case 'toggle':
      if (state.phase === 'REPLAY_PLAYING') return { ...state, phase: 'REPLAY_PAUSED' };
      return { ...state, phase: state.cursor < state.timeline.count - 1 ? 'REPLAY_PLAYING' : 'REPLAY_FINISHED' };
    case 'pause':
      return state.phase === 'REPLAY_PLAYING' ? { ...state, phase: 'REPLAY_PAUSED' } : state;
    case 'restart':
      return { ...state, phase: 'REPLAY_PAUSED', cursor: state.start, instant: state.startInstant };
    case 'switch': {
      if (!samePriceBasis(state.timeline.identity, action.timeline.identity)
        || action.timeline.closeAt(action.timeline.count - 1) > state.ceiling) return state;
      const cursor = action.timeline.indexAt(state.instant);
      if (cursor < 0) return state;
      const start = Math.max(0, action.timeline.indexAt(state.startInstant));
      return { ...state, timeline: action.timeline, start, cursor, phase: 'REPLAY_PAUSED',
        startInstant: Math.max(state.startInstant, action.timeline.closeAt(start)),
      };
    }
    case 'tick':
      if (state.phase !== 'REPLAY_PLAYING') return state;
      return advance(state, 1, true);
    case 'step':
      return advance(state, action.direction, false);
    default:
      return state;
  }
}

function advance(state: ReplaySession, direction: number, playing: boolean): ReplaySession {
  const last = state.timeline.count - 1;
  const cursor = Math.min(last, Math.max(0, state.cursor + direction));
  return { ...state, cursor, instant: cursor === state.cursor ? state.instant : state.timeline.closeAt(cursor), phase: cursor === last && direction > 0 ? 'REPLAY_FINISHED' : playing ? 'REPLAY_PLAYING' : 'REPLAY_PAUSED' };
}
