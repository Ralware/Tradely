/**
 * Base URL for the FastAPI backend.
 *
 * Empty by default: the browser calls `/api/...` on the same origin and the Vite
 * dev server proxies it to FastAPI (see vite.config.ts). Set VITE_API_BASE_URL
 * only when the frontend is hosted separately.
 */
import { validateFinancialResponse } from './financialResponse';

const configuredBase = (import.meta.env.VITE_API_BASE_URL ?? '').trim();
export const API_BASE_URL = configuredBase.replace(/\/+$/, '');

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status = 0, readonly code?: string, readonly detail?: unknown,
    readonly retryAfterSeconds?: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export type QueryValue = string | number | boolean | Array<string | number> | null | undefined;
export type QueryParams = Record<string, QueryValue>;

interface RequestOptions {
  requestId?: string;
  method?: 'GET' | 'POST' | 'DELETE';
  query?: QueryParams;
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
}

export function buildApiUrl(path: string, query?: QueryParams): string {
  const url = `${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`;
  if (!query) {
    return url;
  }
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') {
      continue;
    }
    if (Array.isArray(value)) {
      for (const item of value) {
        params.append(key, String(item));
      }
      continue;
    }
    params.set(key, String(value));
  }
  const serialised = params.toString();
  return serialised ? `${url}?${serialised}` : url;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const controller = new AbortController();
  const timeoutMs = options.timeoutMs ?? 45_000;
  let timedOut = false;
  const timeoutId = globalThis.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const externalSignal = options.signal;
  const forwardAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener('abort', forwardAbort, { once: true });
    }
  }

  const hasBody = options.body !== undefined;

  try {
    const response = await fetch(buildApiUrl(path, options.query), {
      method: options.method ?? 'GET',
      headers: {
        Accept: 'application/json',
        ...(hasBody ? { 'Content-Type': 'application/json' } : {}),
        ...(options.requestId ? { 'X-Tradely-Request-Id': options.requestId } : {}),
      },
      body: hasBody ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
    });

    const raw = await response.text();
    let payload: unknown = null;
    if (raw) {
      try {
        payload = JSON.parse(raw) as unknown;
      } catch {
        payload = raw;
      }
    }

    if (!response.ok) {
      const retryAfter = response.headers.get('Retry-After');
      const retrySeconds = retryAfter && /^\d+$/.test(retryAfter) ? Number(retryAfter)
        : retryAfter && Number.isFinite(Date.parse(retryAfter)) ? Math.max(0, (Date.parse(retryAfter) - Date.now()) / 1000) : undefined;
      let detail = `HTTP ${response.status} ${response.statusText}`;
      if (isRecord(payload) && typeof payload.detail === 'string') {
        detail = payload.detail;
      } else if (isRecord(payload) && Array.isArray(payload.detail)) {
        const fields = payload.detail.flatMap(item => isRecord(item) && Array.isArray(item.loc)
          ? [item.loc.slice(1).join('.') || 'configuration'] : []);
        if (fields.length) detail = 'Check the configuration fields ' + [...new Set(fields)].join(', ') + '.';
      } else if (isRecord(payload) && isRecord(payload.detail)) {
        const info = payload.detail;
        if (info.watchlist_saved === true && info.prefetch_registration === 'failed') {
          detail = `Instrument saved to the watchlist, but prefetch registration failed. Retry Add to Watchlist to reconcile it. ${String(info.error ?? '')}`.trim();
        } else if (typeof info.message === 'string') {
          throw new ApiError(info.message, response.status, typeof info.code === 'string' ? info.code : undefined, info, retrySeconds);
        } else {
          detail = JSON.stringify(info);
        }
      }
      throw new ApiError(detail, response.status, undefined, undefined, retrySeconds);
    }

    try {
      validateFinancialResponse(path, payload, options.method ?? 'GET');
    } catch (error) {
      throw new ApiError(error instanceof Error ? error.message : 'Invalid dataset', response.status, 'INVALID_DATASET',
        isRecord(payload) && Array.isArray(payload.candles) ? payload.candles.length : undefined);
    }
    return payload as T;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    if (error instanceof DOMException && error.name === 'AbortError') {
      if (externalSignal?.aborted) {
        throw error;
      }
      if (timedOut) {
        throw new ApiError(
          'Request timed out. The backend or an upstream data provider did not respond in time.', 0, 'REQUEST_TIMEOUT',
        );
      }
      throw error;
    }
    throw new ApiError(
      error instanceof Error ? error.message : 'Network request failed. Is the backend running?', 0, 'NETWORK_ERROR',
    );
  } finally {
    globalThis.clearTimeout(timeoutId);
    externalSignal?.removeEventListener('abort', forwardAbort);
  }
}
