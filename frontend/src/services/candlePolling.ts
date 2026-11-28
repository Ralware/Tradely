import { marketClosed } from '../utils/freshness';
import type { Candle } from '../types/api';

export interface CandlePollResponse {
  candles?: Candle[];
  forming_candle?: Candle | null;
  forming_bar_excluded?: boolean;
}

export interface PolledCandleState {
  /** `(instrumentId, interval)` identity of the request. */
  key: string;
  /** Monotonic request sequence for this controller. */
  sequence: number;
  candles: Candle[];
  formingCandle: Candle | null;
  receivedAt: number;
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
export function candlePollDelay(market: string, interval: string, now = new Date()): number {
  if (marketClosed(market, now)) return 5 * 60_000;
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

  const pollOnce = async (): Promise<void> => {
    if (stopped || inFlight) return;
    if (options.shouldPoll && !options.shouldPoll()) return;

    const requestGeneration = generation;
    const requestSequence = ++sequence;
    const requestController = new AbortController();
    controller = requestController;
    inFlight = true;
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
      options.onUpdate({
        key: options.key,
        sequence: requestSequence,
        candles: Array.isArray(response.candles) ? response.candles : [],
        formingCandle: response.forming_candle ?? null,
        receivedAt: now(),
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
