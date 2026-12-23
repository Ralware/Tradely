import { useEffect, useState } from 'react';
import { DateField } from '../common/DateField';
import { Select } from '../common/Field';
import { Button } from '../common/Button';
import { backtestService } from '../../services/backtestService';
import type { BacktestPreflight, BacktestRequest } from '../../types/api';

export const todayUtc = () => new Date().toISOString().slice(0, 10);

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
  const serialized = payload && JSON.stringify(payload);
  const [check, setCheck] = useState<{ key: string; data?: BacktestPreflight; error?: string }>();
  useEffect(() => {
    if (!serialized) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void backtestService.preflight(JSON.parse(serialized) as BacktestRequest, controller.signal)
        .then(data => setCheck({ key: serialized, data }))
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            setCheck({ key: serialized, error: error instanceof Error ? error.message : 'Preflight unavailable.' });
          }
        });
    }, 350);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [serialized]);
  return check?.key === serialized ? check : undefined;
}

export function HistoryFields({ start, end, setStart, setEnd, preflight, error }: {
  start: string;
  end: string;
  setStart: (date: string) => void;
  setEnd: (date: string) => void;
  preflight?: BacktestPreflight;
  error?: string;
}) {
  const validEnd = !!end && end <= todayUtc();
  const firstAvailable = preflight?.provider_retention_start ? preflight.recommended_start : null;
  const choices = validEnd ? presets.filter(([months]) =>
    !firstAvailable || monthsBefore(end, months) >= firstAvailable) : [];
  const selected = start ? choices.find(([months]) => monthsBefore(end, months) === start)?.[0] ?? 'custom' : 'all';

  return <div className="space-y-2">
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
      <div className="col-span-2 min-w-0 sm:col-span-1"><Select label="Historical period" value={String(selected)} options={[
        { value: 'all', label: 'Maximum available' },
        ...choices.map(([months, label]) => ({ value: String(months), label })),
        { value: 'custom', label: 'Custom range' },
      ]} onChange={event => {
        const selection = event.target.value;
        if (selection === 'all') setStart('');
        else if (selection === 'custom') setStart(start || monthsBefore(end, 3));
        else setStart(monthsBefore(end, Number(selection)));
      }} /></div>
      <DateField label="Evaluation start (UTC)" value={start} onChange={setStart} />
      <DateField label="Evaluation end (UTC)" value={end} onChange={setEnd} />
    </div>
    <div className="space-y-1 text-xs text-terminal-muted" aria-live="polite">
      {error && <p className="text-terminal-amber">{error}</p>}
      {preflight && <>
        <p>{preflight.required_warmup} full-duration warm-up bars required
          {preflight.estimated_available_observations != null && ` · ${preflight.estimated_available_observations.toLocaleString()} scheduled bars estimated`}</p>
        {preflight.earliest_local && <p>Local history starts {preflight.earliest_local.slice(0, 10)}
          {preflight.latest_confirmed && ` · Latest confirmed ${preflight.latest_confirmed.slice(0, 16).replace('T', ' ')} UTC`}</p>}
        {preflight.provider_retention_start && <p>Remote retention starts {preflight.provider_retention_start.slice(0, 10)} UTC</p>}
        {preflight.blocking_issues.map(message => <p className="text-terminal-amber" key={message}>{message}</p>)}
        {preflight.warnings.map(message => <p key={message}>{message}</p>)}
        {!preflight.runnable && firstAvailable && firstAvailable <= end && start !== firstAvailable &&
          <Button type="button" onClick={() => setStart(firstAvailable)}>Use estimated available start</Button>}
      </>}
    </div>
  </div>;
}
