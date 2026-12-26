import { useCallback, useEffect, useRef, useState } from 'react';
import { DateField } from '../common/DateField';
import { Select } from '../common/Field';
import { Button } from '../common/Button';
import { backtestService } from '../../services/backtestService';
import { ApiError } from '../../services/api';
import type { BacktestPreflight, BacktestRequest } from '../../types/api';

export const todayUtc = () => new Date().toISOString().slice(0, 10);

function serializeRequest(payload: BacktestRequest): string {
  return JSON.stringify(payload, (_key, value: unknown) =>
    value && typeof value === 'object' && !Array.isArray(value)
      ? Object.fromEntries(Object.entries(value).sort(([left], [right]) => left < right ? -1 : left === right ? 0 : 1))
      : value);
}

const pendingChecks = new Map<string, Promise<BacktestPreflight>>();

function checkHistoryOnce(key: string) {
  const pending = pendingChecks.get(key);
  if (pending) return pending;
  const request = backtestService.preflight(JSON.parse(key));
  if (pendingChecks.size >= 8) return request;
  const tracked = request.finally(() => pendingChecks.delete(key));
  pendingChecks.set(key, tracked);
  return tracked;
}

const presets = [
  [3, '3 months'], [6, '6 months'], [12, '1 year'], [24, '2 years'], [60, '5 years'],
] as const;

function monthsBefore(end: string, months: number) {
  const date = new Date(end + 'T00:00:00Z');
  const day = date.getUTCDate();
  date.setUTCDate(1);
  date.setUTCMonth(date.getUTCMonth() - months);
  const last = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0)).getUTCDate();
  date.setUTCDate(Math.min(day, last));
  return date.toISOString().slice(0, 10);
}

export function useHistoryPreflight(payload: BacktestRequest | null) {
  const serialized = payload && serializeRequest(payload);
  const [check, setCheck] = useState<{ key: string; data?: BacktestPreflight; error?: string }>();
  const [attempt, setAttempt] = useState(0);
  const refresh = useCallback(() => setAttempt(current => current + 1), []);
  const pending = useRef(Promise.resolve());
  useEffect(() => {
    window.addEventListener('focus', refresh);
    return () => window.removeEventListener('focus', refresh);
  }, [refresh]);
  useEffect(() => {
    if (!serialized) return;
    const key = serialized;
    let obsolete = false;
    let retries = 0;
    let timer: number;
    function checkHistory() {
      // Let a sent request settle before starting another. Closing the browser
      // connection alone does not stop the server's history check.
      pending.current = pending.current.then(async () => {
        if (obsolete) return;
        try {
          const data = await checkHistoryOnce(key);
          if (!obsolete) setCheck({ key, data });
        } catch (error) {
          if (obsolete) return;
          const busy = error instanceof ApiError && error.status === 429
            && (error.code === 'concurrency_limit' || error.message === 'Too many concurrent API requests');
          if (busy && retries < 3) {
            retries++;
            const delay = Math.max(1, error.retryAfterSeconds ?? 1) * 1000;
            if (delay <= 10_000) {
              timer = window.setTimeout(checkHistory, delay + Math.random() * 200);
              return;
            }
          }
          setCheck({ key, error: busy ? 'History check is busy. Try again shortly.'
            : error instanceof Error ? error.message : 'History check unavailable.' });
        }
      });
    }
    timer = window.setTimeout(checkHistory, 350);
    return () => {
      obsolete = true;
      window.clearTimeout(timer);
    };
  }, [serialized, attempt]);
  return {
    check: check?.key === serialized ? check : undefined,
    refresh,
    retry() {
      setCheck(undefined);
      setAttempt(current => current + 1);
    },
  };
}

export function HistoryFields({ start, end, endMode, setStart, setEnd, setEndMode, preflight, error }: {
  start: string;
  end: string;
  endMode: 'latest' | 'fixed';
  setStart: (date: string) => void;
  setEnd: (date: string) => void;
  setEndMode: (mode: 'latest' | 'fixed') => void;
  preflight?: BacktestPreflight;
  error?: string;
}) {
  const effectiveEnd = endMode === 'latest' ? todayUtc() : end;
  const validEnd = !!effectiveEnd && effectiveEnd <= todayUtc();
  const firstAvailable = preflight?.provider_retention_start ? preflight.recommended_start : null;
  const choices = validEnd ? presets.filter(([months]) =>
    !firstAvailable || monthsBefore(effectiveEnd, months) >= firstAvailable) : [];
  const selected = start ? choices.find(([months]) => monthsBefore(effectiveEnd, months) === start)?.[0] ?? 'custom' : 'all';

  return <div className="backtest-period-fields space-y-2">
    <div className="backtest-period-grid">
      <div className="col-span-2 min-w-0 sm:col-span-1"><Select label="Historical period" value={String(selected)} options={[
        { value: 'all', label: 'Maximum available' },
        ...choices.map(([months, label]) => ({ value: String(months), label })),
        { value: 'custom', label: 'Custom range' },
      ]} onChange={event => {
        const selection = event.target.value;
        if (selection === 'all') setStart('');
        else if (selection === 'custom') setStart(start || monthsBefore(effectiveEnd || todayUtc(), 3));
        else setStart(monthsBefore(effectiveEnd, Number(selection)));
      }} /></div>
      <DateField label="Evaluation start (UTC)" value={start} onChange={setStart} />
      <Select label="Evaluation end mode" value={endMode} options={[
        { value: 'latest', label: 'Latest completed candle' },
        { value: 'fixed', label: 'Fixed historical date' },
      ]} onChange={event => setEndMode(event.target.value === 'fixed' ? 'fixed' : 'latest')} />
      {endMode === 'fixed' && <DateField label="Evaluation end (UTC)" value={end} onChange={setEnd} />}
    </div>
    <div className="space-y-1 text-xs text-terminal-muted" aria-live="polite">
      {error && <p className="text-terminal-amber">{error}</p>}
      {preflight && <>
        {preflight.blocking_issues.map(message => <p className="text-terminal-amber" key={message}>{message}</p>)}
        {preflight.warnings.map(message => <p key={message}>{message}</p>)}
        {!preflight.runnable && firstAvailable && firstAvailable <= effectiveEnd && start !== firstAvailable &&
          <Button type="button" onClick={() => setStart(firstAvailable)}>Use estimated available start</Button>}
      </>}
    </div>
  </div>;
}
