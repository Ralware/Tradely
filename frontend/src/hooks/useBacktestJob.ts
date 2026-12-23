import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../services/api';
import { backtestService } from '../services/backtestService';
import type { BacktestJob, BacktestRequest, BacktestResult } from '../types/api';

const stages: Record<string, string> = {
  queued: 'Queued', preparing: 'Preparing configuration', fetching_history: 'Fetching historical data',
  repairing_history: 'Repairing historical gaps', validating: 'Validating observations',
  calculating_indicators: 'Calculating indicators', simulating: 'Simulating fills',
  calculating_statistics: 'Calculating statistics', saving_results: 'Saving experiment',
  research_trials: 'Evaluating study trials',
};

function storedJob(storageKey: string) {
  try {
    return localStorage.getItem(storageKey);
  } catch {
    return null;
  }
}

export function useBacktestJob(onResult: (result: BacktestResult) => void) {
  return useResearchJob('tradely.backtest.activeJob', backtestService.start, onResult);
}

export function useResearchJob<Payload = BacktestRequest, Result = BacktestResult>(
  storageKey: string,
  startJob: (payload: Payload, signal: AbortSignal) => Promise<BacktestJob<Result>>,
  onResult: (result: Result) => void,
) {
  const [id, setId] = useState(() => storedJob(storageKey));
  const [job, setJob] = useState<BacktestJob<Result>>();
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<{ message: string; detail?: unknown }>();
  const startRequest = useRef<AbortController | null>(null);
  useEffect(() => () => startRequest.current?.abort(), []);
  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    let timer: number;
    function finish() {
      setId(null);
      try {
        localStorage.removeItem(storageKey);
      } catch {
        setError({ message: 'Browser storage is unavailable.' });
      }
    }
    async function poll(identity: string) {
      try {
        const current = await backtestService.job<Result>(identity, controller.signal);
        if (controller.signal.aborted) return;
        setJob(current);
        setError(undefined);
        if (current.stage === 'completed' && current.result) {
          onResult(current.result);
          finish();
        } else if (current.stage === 'failed' || current.stage === 'cancelled') {
          const detail = current.error?.detail;
          const message = typeof detail === 'string' ? detail : detail && typeof detail === 'object'
            && 'message' in detail && typeof detail.message === 'string' ? detail.message : 'Research job failed.';
          if (current.stage === 'failed') setError({ message, detail });
          finish();
        } else {
          timer = window.setTimeout(() => void poll(identity), 650);
        }
      } catch (caught) {
        if (controller.signal.aborted) return;
        setError({ message: caught instanceof Error ? caught.message : 'Research job status unavailable.' });
        if (caught instanceof ApiError && caught.status === 404) finish();
        else timer = window.setTimeout(() => void poll(identity), 2500);
      }
    }
    void poll(id);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [id, onResult, storageKey]);

  async function start(payload: Payload) {
    if (id || startRequest.current) return;
    const controller = new AbortController();
    startRequest.current = controller;
    setStarting(true);
    setJob(undefined);
    setError(undefined);
    try {
      const accepted = await startJob(payload, controller.signal);
      if (controller.signal.aborted) return;
      try {
        localStorage.setItem(storageKey, accepted.id);
      } catch {
        setError({ message: 'Browser storage is unavailable. This job cannot be restored after navigation.' });
      }
      setJob(accepted);
      setId(accepted.id);
    } catch (caught) {
      if (!controller.signal.aborted) setError({
        message: caught instanceof Error ? caught.message : 'Unable to queue backtest.',
        detail: caught instanceof ApiError ? caught.detail : undefined,
      });
    } finally {
      startRequest.current = null;
      if (!controller.signal.aborted) setStarting(false);
    }
  }

  async function cancel() {
    if (!id) return;
    try {
      await backtestService.cancel(id);
    } catch (caught) {
      setError({ message: caught instanceof Error ? caught.message : 'Could not cancel the job.' });
    }
  }

  return {
    active: starting || Boolean(id), canCancel: Boolean(id) && job?.stage !== 'saving_results',
    label: id && job ? `${stages[job.stage] ?? job.stage} · ${job.label} · ${job.elapsed_seconds}s`
      : id || starting ? 'Preparing research job' : undefined,
    cancelled: job?.stage === 'cancelled', error, clearError: () => setError(undefined), start, cancel,
    trialsProcessed: job?.trials_processed,
  };
}
