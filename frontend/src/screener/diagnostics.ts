import { ApiError } from '../services/api';
import type { Instrument } from '../types/api';
import type { Row } from './scan';

export type Category = 'RATE_LIMITED' | 'REQUEST_TIMEOUT' | 'NETWORK_ERROR' | 'UNSUPPORTED_INSTRUMENT'
  | 'UNSUPPORTED_TIMEFRAME' | 'INSUFFICIENT_HISTORY' | 'MISSING_CANDLES' | 'INVALID_OHLCV'
  | 'STALE_DATA' | 'INDICATOR_EXECUTION_ERROR' | 'FILTER_EVALUATION_ERROR'
  | 'CONDITION_UNAVAILABLE' | 'PROVIDER_UNAVAILABLE' | 'CANCELLED' | 'UNKNOWN_ERROR';
export type Stage = 'Listing' | 'Timeframe' | 'Retrieval' | 'Validation' | 'Warm-up'
  | 'Indicator' | 'Filter' | 'Worker';
export interface Attempt {
  retries: number;
  lastAttempt: number;
  received: number;
  http?: number;
  retrieval: number;
  queued: number;
  lookup: number;
  cached?: boolean;
}
export function attempt(): Attempt {
  return { retries: 0, lastAttempt: Date.now(), received: 0, retrieval: 0, queued: 0, lookup: 0 };
}
export interface Diagnostic extends Attempt {
  instrument: string;
  symbol: string;
  exchange: string;
  frame: string;
  condition?: string;
  stage: Stage;
  category: Category;
  message: string;
  required: number;
  duration: number;
  recoverable: boolean;
}
export class ScanError extends Error {
  constructor(readonly category: Category, message: string, readonly recoverable = false) {
    super(message);
  }
}

function safeMessage(error: unknown) {
  const message = error instanceof Error ? error.message : typeof error === 'string' ? error : 'Unexpected processing failure';
  return message.replace(/https?:\/\/[^\s]+/gi, '[URL]')
    .replace(/(?:authorization|bearer|cookie|password|secret|token|api[-_ ]?key|signature|credential)\b.*/gi, '[redacted]')
    .replace(/[?&][^\s]+/g, '[query]').replace(/[\r\n\t]/g, ' ').slice(0, 350);
}

export function classify(error: unknown, stage: Stage): ScanError {
  const message = safeMessage(error);
  if (error instanceof ScanError) return new ScanError(error.category, message, error.recoverable);
  if (error instanceof Error && error.name === 'AbortError') return new ScanError('CANCELLED', 'Scan cancelled');
  if (stage === 'Indicator') return new ScanError('INDICATOR_EXECUTION_ERROR', message);
  if (stage === 'Filter') return new ScanError('FILTER_EVALUATION_ERROR', message);
  if (error instanceof ApiError) {
    if (error.code === 'INVALID_DATASET') return new ScanError('INVALID_OHLCV', message);
    if ([418, 429].includes(error.status) || /rate limit|cooling down/i.test(message))
      return new ScanError('RATE_LIMITED', message, true);
    if (error.code === 'REQUEST_TIMEOUT' || [408, 504].includes(error.status) || /timed? ?out/i.test(message))
      return new ScanError('REQUEST_TIMEOUT', message, true);
    if (error.status === 0) return new ScanError('NETWORK_ERROR', message, true);
    if (/interval|timeframe/i.test(message) && [400, 422].includes(error.status))
      return new ScanError('UNSUPPORTED_TIMEFRAME', message);
    if (/no (completed .*|valid OHLC )?candles|no history/i.test(message)) return new ScanError('INSUFFICIENT_HISTORY', message);
    if ([404, 422].includes(error.status) || /unknown .*pair|not a verified|unsupported symbol/i.test(message))
      return new ScanError('UNSUPPORTED_INSTRUMENT', message);
    if (error.status >= 500 || [403, 451].includes(error.status))
      return new ScanError('PROVIDER_UNAVAILABLE', message, [500, 502, 503].includes(error.status));
  }
  if (stage === 'Validation') return new ScanError('INVALID_OHLCV', message);
  return new ScanError('UNKNOWN_ERROR', message);
}
export function diagnostic(item: Instrument, frame: string, stage: Stage, error: unknown, info: Attempt,
  required: number, duration: number, condition?: string): Diagnostic {
  const reason = classify(error, stage);
  const received = error instanceof ApiError && error.code === 'INVALID_DATASET' && typeof error.detail === 'number'
    ? error.detail : info.received;
  return { ...info, received, instrument: item.instrument_id, symbol: item.symbol, exchange: item.exchange, frame, stage,
    category: reason.category, message: reason.message, recoverable: reason.recoverable,
    http: error instanceof ApiError ? error.status || undefined : info.http,
    required, duration: Math.round(duration), condition };
}

export function status(row: Row) {
  if (row.diagnostics.some(d => d.category === 'CANCELLED')) return 'cancelled';
  if (!row.eligible) return row.diagnostics.length && row.diagnostics.every(d =>
    d.category === 'UNSUPPORTED_INSTRUMENT' || d.category === 'UNSUPPORTED_TIMEFRAME') ? 'skipped' : 'failed';
  return row.unavailable ? 'partial' : 'evaluated';
}
export function statistics(rows: Row[], requested: number) {
  const totals = { requested, evaluated: 0, matched: 0, nonMatches: 0, partial: 0, failed: 0, skipped: 0,
    cancelled: 0, attempted: 0, errors: 0, unavailable: 0, conditions: 0, coverage: 0 };
  for (const row of rows) {
    const state = status(row);
    totals[state]++;
    if (row.attempted) totals.attempted++;
    if (state === 'evaluated') row.pass ? totals.matched++ : totals.nonMatches++;
    if (row.errors) totals.errors++;
    if (row.unavailable) totals.unavailable++;
    totals.conditions += row.unavailable;
  }
  totals.coverage = requested ? Math.floor(10000 * totals.evaluated / requested) / 100 : 0;
  return totals;
}
