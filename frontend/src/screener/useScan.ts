import { useEffect, useRef, useState } from 'react';
import type { Instrument } from '../types/api';
import { compactTimeframe } from '../utils/timeframes';
import { rules, validate, type Query } from './query';
import { registry } from './registry';
import type { Job, Row, Message } from './scan';
import { remember, type Preset } from './presets';
import { knownPeriodClose, periodKey } from '../indicators/periods';

export function useScan() {
  const worker = useRef<Worker | null>(null),
    generation = useRef(0);
  const [rows, setRows] = useState<Row[]>([]),
    [error, fail] = useState(''),
    [running, busy] = useState(false);
  const [live, auto] = useState(false),
    [interval, pace] = useState('60');
  const [log, record] = useState<string[]>([]),
    [fresh, highlight] = useState(new Set<string>());
  const [summary, finish] = useState(''),
    [requested, count] = useState(0);
  const prev = useRef(new Map<string, boolean>()),
    last = useRef(new Map<string, number>()),
    key = useRef('');
  const timer = useRef<number | undefined>(undefined);
  function cancel() {
    generation.current++;
    window.clearTimeout(timer.current);
    worker.current?.terminate();
    worker.current = null;
    auto(false);
    busy(false);
    if (running) finish('Cancelled · partial results');
  }
  function clear() {
    cancel();
    setRows([]);
    finish('');
    count(0);
    fail('');
    highlight(new Set());
    prev.current.clear();
    record([]);
  }
  useEffect(
    () => () => {
      generation.current++;
      window.clearTimeout(timer.current);
      worker.current?.terminate();
    },
    []
  );
  function start(q: Query, items: Instrument[], cutoff?: number, preset?: Preset, continuous = false, refresh = false) {
    const idle = running ? null : worker.current;
    if (idle) worker.current = null;
    cancel();
    fail('');
    try {
      validate(q);
      if (!items.length) throw Error('No listings selected. Search for an instrument or change the universe.');
      if (cutoff !== undefined && (!Number.isFinite(cutoff) || cutoff > Date.now()))
        throw Error('Select a valid past date and time.');
      const fingerprint = JSON.stringify([q, cutoff, preset?.id]);
      if (key.current !== fingerprint) {
        prev.current.clear();
        key.current = fingerprint;
        record([]);
      }
      remember(q);
      if (continuous && preset?.alert && 'Notification' in window && Notification.permission === 'default')
        void Notification.requestPermission().catch(() => undefined);
      count(items.length);
      auto(continuous);
      const active = idle ?? new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' });
      worker.current = active;
      const token = generation.current;
      const failed = (message: string) => {
        if (generation.current === token) {
          cancel();
          fail(message);
          finish('Stopped · partial results');
        }
      };
      active.onerror = () => failed('Worker stopped. Reload to retry.');
      function cycle(force: boolean) {
        if (generation.current !== token) return;
        busy(true);
        finish('');
        setRows([]);
        highlight(new Set());
        const results: Row[] = [],
          added = new Set<string>();
        const job: Job = { token, query: q, items, cutoff, refresh: force };
        active.onmessage = ({ data }: MessageEvent<Message>) => {
          if (generation.current !== data.token) return;
          if (data.error) {
            failed(data.error);
            return;
          }
          const row = data.row;
          if (row) {
            results.push(row);
            const id = row.item.instrument_id,
              previous = prev.current.get(id);
            if (!row.unavailable || row.pass) {
              prev.current.set(id, row.pass);
              if (previous !== undefined && row.pass !== previous) {
                const msg =
                  row.item.symbol +
                  ' · ' +
                  (row.pass ? 'New match' : 'No longer matches') +
                  ' · ' +
                  new Date().toLocaleTimeString();
                if (row.pass) added.add(id);
                const cooldownKey = preset?.id + '/' + id;
                let notice = '';
                if (
                  continuous &&
                  preset?.alert &&
                  row.pass &&
                  Date.now() - (last.current.get(cooldownKey) ?? 0) >= preset.cooldown * 60000
                ) {
                  last.current.set(cooldownKey, Date.now());
                  notice = [
                    preset.name,
                    ...rules(q.root).map(
                      (r) =>
                        compactTimeframe(r.frame) + ' · ' + registry.get(r.feature)!.name + ' · ' + row.cells[r.id].text
                    ),
                    row.matched + '/' + row.eligible + ' conditions matched',
                  ].join('\n');
                  if ('Notification' in window && Notification.permission === 'granted') {
                    try {
                      new Notification('New Smart Screener Match · ' + row.item.symbol, { body: notice });
                    } catch {
                      /* in-page history remains available */
                    }
                  }
                }
                record((old) => [msg + (notice ? '\n' + notice : ''), ...old].slice(0, 100));
              }
            }
            setRows([...results]);
            highlight(new Set(added));
          }
          if (data.done) {
            busy(false);
            const partial = results.some((r) => r.errors || r.unavailable || r.issues.length);
            finish(
              (partial ? 'Partial coverage' : 'Finished') +
                ' · ' +
                new Date().toLocaleTimeString() +
                ' · ' +
                Math.round(data.elapsed!) +
                ' ms'
            );
            if (continuous) {
              let ms = Number(interval) * 1000;
              if (interval === 'close' && !items.every((x) => x.market === 'crypto')) ms = 60000;
              else if (interval === 'close') {
                const now = Date.now() / 1000;
                ms = Math.min(
                  ...rules(q.root).map(
                    (r) =>
                      ((knownPeriodClose(periodKey(now, r.frame, '1m', 'crypto'), r.frame, 'crypto') ?? now + 60) -
                        now +
                        5) *
                      1000
                  )
                );
              }
              // Monthly closes can be further away than one browser timer permits.
              const due = Date.now() + Math.max(5000, ms);
              const schedule = () => {
                if (generation.current !== token) return;
                const remaining = due - Date.now();
                if (remaining <= 0) cycle(true);
                else timer.current = window.setTimeout(schedule, Math.min(remaining, 2_000_000_000));
              };
              schedule();
            }
          }
        };
        active.postMessage(job);
      }
      cycle(refresh);
    } catch (e) {
      idle?.terminate();
      auto(false);
      fail(e instanceof Error ? e.message : 'Scan failed');
    }
  }
  return { start, clear, cancel, running, rows, live, log, fresh, error, summary, requested, interval, pace };
}
