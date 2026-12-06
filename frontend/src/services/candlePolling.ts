import type { Candle, OpenComparison } from '../types/api';
import type { DatasetIdentity } from './datasetIdentity';

export interface CandlePollResponse {
  candles?: Candle[];
  forming_candle?: Candle | null;
  forming_bar_excluded?: boolean;
  server_time?: string;
  market_status?: string;
  exchange_timezone?: string;
  dataset_identity?: DatasetIdentity;
  daily_revision?: number;
  comparison?: OpenComparison;
}

export interface PolledCandleState {
  /** `(instrumentId, interval)` identity of the request. */
  key: string;
  /** Monotonic request sequence for this controller. */
  sequence: number;
  candles: Candle[];
  formingCandle: Candle | null;
  receivedAt: number;
  clockOffset?: number;
  marketStatus?: string;
  exchangeTimezone?: string;
  datasetIdentity?: DatasetIdentity;
  dailyRevision?: number;
  comparison?: OpenComparison;
}

export interface CandlePollControllerOptions {
  key: string;
  fetch: (signal: AbortSignal) => Promise<CandlePollResponse>;
  onUpdate: (state: PolledCandleState) => void;
  onError?: (error: unknown) => void;
  onContractMismatch?: (message: string) => void;
  intervalMs?: number | (() => number);
  shouldPoll?: () => boolean;
  now?: () => number;
}

export interface CandlePollController {
  start(): void;
  stop(): void;
  pollOnce(): Promise<void>;
  isActive(): boolean;
}

/** Forming candles can change before their interval ends. Prefer a shorter
 * cadence on minute charts and slow down outside regular equity sessions. */
export function candlePollDelay(market: string, interval: string, _now = new Date()): number {
  if (market === 'crypto') return 2_000;

  if (interval === '1m') return 10_000;
  if (interval.endsWith('m')) return 15_000;
  if (interval.endsWith('h')) return 30_000;
  return 60_000;
}

/**
 * Adaptive candle poller with sequence tagging, abort-on-stop and
 * failure-safe state. It intentionally keeps the previous state when a
 * request fails; only a successful, newer response is applied.
 */
export function createCandlePollController(
  options: CandlePollControllerOptions,
): CandlePollController {
  let failures = 0;
  const now = options.now ?? (() => Date.now());
  let stopped = true;
  let inFlight = false;
  let sequence = 0;
  let lastApplied = 0;
  let generation = 0;
  let controller: AbortController | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;

  let confirmed: Candle[] = [];

  const pollOnce = async (): Promise<void> => {
    if (stopped || inFlight) return;
    if (options.shouldPoll && !options.shouldPoll()) return;

    const requestGeneration = generation;
    const requestSequence = ++sequence;
    const requestController = new AbortController();
    controller = requestController;
    inFlight = true;
    const sentAt = now();
    try {
      const response = await options.fetch(requestController.signal);
      if (
        stopped
        || requestGeneration !== generation
        || requestSequence < lastApplied
        || requestController.signal.aborted
      ) {
        return;
      }
      if (response.forming_bar_excluded === true && !response.forming_candle) {
        options.onContractMismatch?.(
          'forming_bar_excluded=true but forming_candle is null',
        );
      }
      failures = 0;
      lastApplied = requestSequence;
      const receivedAt = now();
      const serverTime = Date.parse(response.server_time ?? '');
      const nextConfirmed = Array.isArray(response.candles) ? response.candles : [];
      if (confirmed.length !== nextConfirmed.length || !confirmed.every((bar, index) => {
        const next = nextConfirmed[index];
        return bar.timestamp === next.timestamp && bar.open === next.open && bar.high === next.high
          && bar.low === next.low && bar.close === next.close && bar.volume === next.volume;
      })) confirmed = nextConfirmed;
      options.onUpdate({
        key: options.key,
        sequence: requestSequence,
        candles: confirmed,
        formingCandle: response.forming_candle ?? null,
        receivedAt,
        clockOffset: Number.isFinite(serverTime) ? serverTime - (sentAt + receivedAt) / 2 : undefined,
        marketStatus: response.market_status,
        exchangeTimezone: response.exchange_timezone,
        datasetIdentity: response.dataset_identity,
        dailyRevision: response.daily_revision,
        comparison: response.comparison,
      });
    } catch (error) {
      if (
        stopped
        || requestGeneration !== generation
        || requestController.signal.aborted
      ) {
        return;
      }
      failures = Math.min(failures + 1, 6);
      options.onError?.(error);
    } finally {
      if (controller === requestController) {
        controller = null;
        inFlight = false;
      }
    }
  };

  function schedule(): void {
    if (stopped) return;
    const base = typeof options.intervalMs === 'function' ? options.intervalMs() : options.intervalMs ?? 15_000;
    const delay = Math.max(base, Math.min(5 * 60_000, base * 2 ** failures));
    timer = setTimeout(() => {
      const scheduledGeneration = generation;
      void pollOnce().finally(() => {
        if (generation === scheduledGeneration) schedule();
      });
    }, delay);
  }

  return {
    start(): void {
      if (!stopped) return;
      generation += 1;
      sequence = 0;
      lastApplied = 0;
      confirmed = [];
      stopped = false;
      failures = 0;
      const startedGeneration = generation;
      void pollOnce().finally(() => {
        if (generation === startedGeneration) schedule();
      });
    },
    stop(): void {
      stopped = true;
      generation += 1;
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
      controller?.abort();
      controller = null;
      inFlight = false;
    },
    pollOnce,
    isActive(): boolean {
      return !stopped;
    },
  };
}
