import { apiRequest } from './api';
import { observeSnapshotDataset } from './analyticsSnapshotLoader';
import { candlePollDelay, createCandlePollController, type PolledCandleState } from './candlePolling';
import { isDatasetIdentity } from './datasetIdentity';

export interface LiveObservation {
  state: PolledCandleState | null;
  error: boolean;
}
type Listener = (observation: LiveObservation) => void;
interface Subscription {
  listeners: Set<Listener>;
  observation: LiveObservation;
  stop: () => void;
}

const subscriptions = new Map<string, Subscription>();

export function subscribeLiveCandles(instrumentId: string, market: string, interval: string, listener: Listener): () => void {
  const key = instrumentId + '\u0000' + interval;
  let subscription = subscriptions.get(key);
  if (!subscription) {
    const viewer = crypto.randomUUID();
    const listeners = new Set<Listener>();
    const entry: Subscription = {
      listeners,
      observation: { state: null, error: false },
      stop: () => {
        controller.stop();
        window.removeEventListener('online', resume);
        window.removeEventListener('offline', disconnect);
        document.removeEventListener('visibilitychange', resume);
        void apiRequest('/api/market/live-subscription', { method: 'DELETE', query: { viewer }, timeoutMs: 3_000 })
          .catch(() => undefined);
      },
    };
    function publish(observation: LiveObservation) {
      entry.observation = observation;
      for (const notify of listeners) notify(observation);
    }
    const controller = createCandlePollController({
      key,
      intervalMs: () => candlePollDelay(market, interval),
      shouldPoll: () => !document.hidden && navigator.onLine,
      fetch: signal => apiRequest('/api/market/live-candle', {
        query: { instrument_id: instrumentId, interval, viewer }, signal, timeoutMs: 8_000,
      }),
      onUpdate: state => {
        if (isDatasetIdentity(state.datasetIdentity)) observeSnapshotDataset(instrumentId, interval, state.datasetIdentity);
        publish({ state, error: false });
      },
      onError: () => publish({ state: entry.observation.state, error: true }),
    });
    const disconnect = () => publish({ state: entry.observation.state, error: true });
    const resume = () => { if (!document.hidden) void controller.pollOnce(); };
    subscriptions.set(key, entry);
    subscription = entry;
    window.addEventListener('online', resume);
    window.addEventListener('offline', disconnect);
    document.addEventListener('visibilitychange', resume);
    controller.start();
  }
  const entry = subscription;
  entry.listeners.add(listener);
  listener(entry.observation);
  return () => {
    entry.listeners.delete(listener);
    if (entry.listeners.size) return;
    // A synchronous replacement consumer (including React Strict Mode's
    // effect probe) can keep using the same controller.
    queueMicrotask(() => {
      if (entry.listeners.size || subscriptions.get(key) !== entry) return;
      subscriptions.delete(key);
      entry.stop();
    });
  };
}
