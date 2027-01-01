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
  cancellation_requested: 'Cancellation requested',
};

function storedJob(storageKey: string) {
  try {
    return localStorage.getItem(storageKey);
  } catch {
    return null;
  }
}

function clearStoredJob(storageKey: string, id: string) {
  try {
    if (storedJob(storageKey) === id) localStorage.removeItem(storageKey);
  } catch {
    // An unavailable store does not prevent the current tab from releasing a job.
  }
}

export function useBacktestJob(onResult: (result: BacktestResult) => void) {
  return useResearchJob('tradely.backtest.activeJob', backtestService.start, onResult, 'backtest');
}

export function useResearchJob<Payload = BacktestRequest, Result = BacktestResult>(
  storageKey: string,
  startJob: (payload: Payload, signal: AbortSignal, requestId: string) => Promise<BacktestJob<Result>>,
  onResult: (result: Result) => void,
  kind: 'backtest' | 'study' | 'dataset',
  discover = true,
) {
  const [id, setId] = useState(() => storedJob(storageKey));
  const [job, setJob] = useState<BacktestJob<Result>>();
  const [starting, setStarting] = useState(false);
  const [trackingPaused, setTrackingPaused] = useState(false);
  const [error, setError] = useState<{ message: string; detail?: unknown }>();
  const startRequest = useRef<AbortController | null>(null);
  useEffect(() => () => startRequest.current?.abort(), []);
  useEffect(() => {
    if (!discover) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      if (!storedJob(storageKey) && !startRequest.current) {
        void backtestService.active<Result>(kind, controller.signal).then(response => {
          const first = response.jobs?.[0];
          if (first && !controller.signal.aborted && !startRequest.current) setId(current => current ?? first.id);
        }).catch(() => { /* A subsequent submission or refresh can retry discovery. */ });
      }
    }, kind === 'dataset' ? 1200 : 800);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [discover, kind, storageKey]);
  useEffect(() => {
    if (!id || trackingPaused) return;
    const controller = new AbortController();
    let timer: number;
    let missing = 0;
    let failures = 0;
    function finish(identity: string) {
      setId(null);
      clearStoredJob(storageKey, identity);
    }
    async function poll(identity: string) {
      let readingArchive = false;
      try {
        const current = await backtestService.job<Result>(identity, controller.signal);
        if (controller.signal.aborted) return;
        if (current.id !== identity) throw new Error('The server returned a different research job.');
        setJob(current);
        missing = 0;
        if ((current.stage === 'completed' || current.stage === 'partially_completed') && current.result) {
          setError(undefined);
          onResult(current.result);
          finish(identity);
        } else if (current.stage === 'completed' && current.experiment_id) {
          readingArchive = true;
          const saved = await backtestService.reopen(current.experiment_id, controller.signal);
          if (controller.signal.aborted) return;
          setError(undefined);
          onResult(saved as Result);
          finish(identity);
        } else if (['completed', 'partially_completed'].includes(current.stage)) {
          setError({ message: 'The local server restarted. Resume the study to retrieve its checkpointed results.' });
          finish(identity);
        } else if (['failed', 'cancelled', 'interrupted'].includes(current.stage)) {
          if (current.stage === 'failed' && current.result) onResult(current.result);
          const detail = current.error?.detail;
          const message = typeof detail === 'string' ? detail : detail && typeof detail === 'object'
            && 'message' in detail && typeof detail.message === 'string' ? detail.message : 'Research job failed.';
          setError(current.stage === 'cancelled' ? undefined : { message, detail });
          finish(identity);
        } else {
          if (!Object.hasOwn(stages, current.stage)) throw new Error('The server returned an unknown research job stage.');
          failures = 0;
          setError(undefined);
          timer = window.setTimeout(() => void poll(identity), document.hidden ? 2500 : 650);
        }
      } catch (caught) {
        if (controller.signal.aborted) return;
        const message = caught instanceof Error ? caught.message : 'Research job status unavailable.';
        const notFound = caught instanceof ApiError && (caught.status === 404 || caught.status === 410);
        setError({ message: readingArchive ? 'The completed backtest could not be reopened. ' + message : message });
        if (readingArchive && (notFound || (caught instanceof ApiError && caught.status === 422))) {
          finish(identity);
          return;
        }
        missing = notFound ? missing + 1 : 0;
        failures++;
        if (missing >= 5) finish(identity);
        else if (failures >= (notFound ? 5 : 3)) setTrackingPaused(true);
        else timer = window.setTimeout(() => void poll(identity), 2500);
      }
    }
    void poll(id);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [id, onResult, storageKey, trackingPaused]);

  function retryTracking() {
    setError(undefined);
    setTrackingPaused(false);
  }

  function stopTracking() {
    if (!id) return;
    clearStoredJob(storageKey, id);
    setId(null);
    setJob(undefined);
    setTrackingPaused(false);
    setError({ message: 'Job tracking stopped in this tab. The server may still be processing it.' });
  }

  async function start(payload: Payload) {
    if (id || startRequest.current) return;
    const controller = new AbortController();
    const requestId = crypto.randomUUID().replaceAll('-', '');
    startRequest.current = controller;
    setStarting(true);
    setJob(undefined);
    setError(undefined);
    try {
      localStorage.setItem(storageKey, requestId);
    } catch {
      setError({ message: 'Browser storage is unavailable. This job cannot be restored after navigation.' });
    }
    try {
      const accepted = await startJob(payload, controller.signal, requestId);
      if (controller.signal.aborted) return;
      try {
        localStorage.setItem(storageKey, accepted.id);
      } catch {
        setError({ message: 'Browser storage is unavailable. This job cannot be restored after navigation.' });
      }
      setJob(accepted);
      setId(accepted.id);
    } catch (caught) {
      if (!controller.signal.aborted) {
        if (!(caught instanceof ApiError) || caught.status === 0
          || (caught.status >= 500 && caught.code !== 'research_journal_unavailable')) {
          setId(requestId);
        } else {
          try {
            if (storedJob(storageKey) === requestId) localStorage.removeItem(storageKey);
          } catch {
            // The API error remains available even when browser storage fails.
          }
          setError({ message: caught.message, detail: caught.detail });
        }
      }
    } finally {
      startRequest.current = null;
      if (!controller.signal.aborted) setStarting(false);
    }
  }

  async function cancel() {
    if (!id) return;
    try {
      const cancelled = await backtestService.cancel(id);
      setJob(current => current?.id === id ? { ...current, stage: cancelled.stage } : current);
      retryTracking();
    } catch (caught) {
      setError({ message: caught instanceof Error ? caught.message : 'Could not cancel the job.' });
    }
  }

  return {
    active: starting || Boolean(id), canCancel: Boolean(id) && !['saving_results', 'cancellation_requested', 'cancelled'].includes(job?.stage ?? ''),
    trackingPaused, retryTracking, stopTracking,
    label: trackingPaused ? 'Job status unavailable. Tracking paused.'
      : id && job ? `${stages[job.stage] ?? job.stage} · ${job.label} · ${job.elapsed_seconds}s`
      : id || starting ? 'Preparing research job' : undefined,
    cancelled: job?.stage === 'cancelled', error, clearError: () => setError(undefined), start, cancel,
    trialsProcessed: job?.trials_processed, trialsPlanned: job?.trials_planned, trialsFailed: job?.trials_failed,
  };
}
