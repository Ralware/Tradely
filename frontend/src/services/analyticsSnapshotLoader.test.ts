import { describe, expect, it, vi } from 'vitest';
import { loadAnalyticsSnapshot, type SnapshotLoadDependencies } from './analyticsSnapshotLoader';
import type { PreparedSnapshot } from './snapshotStore';

const identity = 'global:NASDAQ:MSFT';
const dataset = { provider_id: 'yahoo_finance', provider_symbol: 'MSFT', adjustment_mode: 'split_adjusted',
  session_policy: 'regular:NASDAQ', aggregation_version: 'native', dataset_revision: 1,
  action_basis_revision: 0, price_basis_status: 'verified' as const };
function snapshot(overrides: Record<string, unknown> = {}): PreparedSnapshot {
  const fp = typeof overrides.fingerprint === 'string' ? overrides.fingerprint : 'fingerprint-1';
  const now = new Date().toISOString();
  return {
    schema_version: 5,
    interval: '1d',
    fingerprint: fp,
    generated_at: now,
    analysis: { fingerprint: fp, is_stale: false, market: 'global', interval: '1d', as_of: now, candles: [{ close: 12 }] },
    indicator_series: { fingerprint: fp, series: [{ close: 12 }] },
    technical_ratings: { fingerprint: fp, summary: { overall: { available: 1 } } },
    ...overrides,
    provenance: { ...dataset, ohlcv_fingerprint: fp, instrument_id: identity, data_freshness: 'fresh',
      latest_candle_timestamp: now, ...(overrides.provenance as object | undefined) },
  } as PreparedSnapshot;
}
function dependencies(overrides: Partial<SnapshotLoadDependencies> = {}): SnapshotLoadDependencies {
  return {
    readLocal: vi.fn(async () => undefined),
    writeLocal: vi.fn(async () => undefined),
    request: vi.fn(async () => snapshot()),
    ...overrides,
  };
}

describe('loadAnalyticsSnapshot', () => {
  it('skips incompatible local history and rejects a late pre-split response', async () => {
    const local = snapshot();
    const onCached = vi.fn();
    const current = { ...dataset, dataset_revision: 2, action_basis_revision: 1 };
    const io = dependencies({ readIdentity: async () => current, readLocal: async () => local, request: async () => local });
    await expect(loadAnalyticsSnapshot(identity, '1d', { dependencies: io, onCached }))
      .rejects.toThrow('outdated or incompatible');
    expect(onCached).not.toHaveBeenCalled();
    expect(io.writeLocal).not.toHaveBeenCalled();
  });
  it('reuses a complete fresh local snapshot without a market request', async () => {
    const local = snapshot();
    const io = dependencies({ readLocal: vi.fn(async () => local) });
    const onCached = vi.fn();

    const loaded = await loadAnalyticsSnapshot(identity, '1d', { dependencies: io, onCached });

    expect(loaded).toBe(local);
    expect(onCached).toHaveBeenCalledWith(local);
    expect(io.request).not.toHaveBeenCalled();
    expect(io.writeLocal).not.toHaveBeenCalled();
  });

  it('does not reuse a complete local snapshot for the wrong timeframe', async () => {
    const wrongTimeframe = snapshot({ interval: '5m' });
    const latest = snapshot();
    const io = dependencies({
      readLocal: vi.fn(async () => wrongTimeframe),
      request: vi.fn(async () => latest),
    });

    await expect(loadAnalyticsSnapshot(identity, '1d', { dependencies: io })).resolves.toBe(latest);
    expect(io.request).toHaveBeenCalledTimes(1);
  });

  it('keeps the cached chart visible while requesting the selected stock latest candle', async () => {
    const local = snapshot({ schema_version: 5 });
    const latest = snapshot({ schema_version: 5, fingerprint: 'latest-fingerprint' });
    latest.analysis.fingerprint = 'latest-fingerprint';
    latest.technical_ratings.fingerprint = 'latest-fingerprint';
    const io = dependencies({
      readLocal: vi.fn(async () => local),
      request: vi.fn(async () => latest),
    });
    const onCached = vi.fn();

    await expect(loadAnalyticsSnapshot(identity, '1d', {
      dependencies: io, onCached, refreshLatest: true,
    })).resolves.toBe(latest);

    expect(onCached).toHaveBeenCalledWith(local);
    expect(io.request).toHaveBeenCalledWith(identity, '1d', undefined, true);
    expect(io.writeLocal).toHaveBeenCalledWith(identity, '1d', latest);
  });

  it('shares one backend request between concurrent consumers', async () => {
    let release!: (value: PreparedSnapshot) => void;
    const io = dependencies({
      request: vi.fn(() => new Promise<PreparedSnapshot>((resolve) => { release = resolve; })),
    });

    const first = loadAnalyticsSnapshot(identity, '1d', { dependencies: io });
    const second = loadAnalyticsSnapshot(identity, '1d', { dependencies: io });
    await vi.waitFor(() => expect(typeof release).toBe('function'));
    release(snapshot());

    await expect(first).resolves.toMatchObject({ fingerprint: 'fingerprint-1' });
    await expect(second).resolves.toMatchObject({ fingerprint: 'fingerprint-1' });
    expect(io.request).toHaveBeenCalledTimes(1);
    expect(io.writeLocal).toHaveBeenCalledTimes(1);
  });

  it('reuses the validated snapshot after navigating away and back', async () => {
    const asOf = new Date(Date.now() - 60_000).toISOString();
    const live = snapshot({
      analysis: {
        fingerprint: 'fingerprint-1',
        is_stale: false,
        market: 'global',
        interval: '1d',
        as_of: asOf,
        candles: [{ close: 12 }],
      },
      provenance: {
        ohlcv_fingerprint: 'fingerprint-1',
        instrument_id: identity,
        data_freshness: 'fresh',
        latest_candle_timestamp: asOf,
      },
    });
    let stored: PreparedSnapshot | undefined;
    const io = dependencies({
      readLocal: vi.fn(async () => stored),
      writeLocal: vi.fn(async (_id, _interval, value) => { stored = value; }),
      request: vi.fn(async () => live),
    });

    await loadAnalyticsSnapshot(identity, '1d', { dependencies: io });
    await loadAnalyticsSnapshot(identity, '1d', { dependencies: io });

    expect(io.request).toHaveBeenCalledTimes(1);
    expect(io.writeLocal).toHaveBeenCalledTimes(1);
  });

  it('manual refresh bypasses local freshness but still deduplicates', async () => {
    const local = snapshot();
    const refreshed = snapshot({ fingerprint: 'fingerprint-2' });
    refreshed.analysis.fingerprint = 'fingerprint-2';
    refreshed.technical_ratings.fingerprint = 'fingerprint-2';
    const io = dependencies({
      readLocal: vi.fn(async () => local),
      request: vi.fn(async () => refreshed),
    });

    const first = loadAnalyticsSnapshot(identity, '1d', {
      dependencies: io,
      forceRefresh: true,
    });
    const second = loadAnalyticsSnapshot(identity, '1d', {
      dependencies: io,
      forceRefresh: true,
    });

    await expect(first).resolves.toBe(refreshed);
    await expect(second).resolves.toBe(refreshed);
    expect(io.request).toHaveBeenCalledTimes(1);
  });

  it('fetches, validates, and persists one timeframe on a cache miss', async () => {
    const live = snapshot();
    const io = dependencies({ request: vi.fn(async () => live) });

    const loaded = await loadAnalyticsSnapshot(identity, '1d', { dependencies: io });

    expect(loaded).toBe(live);
    expect(io.request).toHaveBeenCalledWith(identity, '1d', undefined);
    expect(io.writeLocal).toHaveBeenCalledWith(identity, '1d', live);
  });

  it('does not trust an incomplete local record and repairs it via the live path', async () => {
    const incomplete = snapshot({ schema_version: 2 });
    const live = snapshot({ fingerprint: 'repaired' });
    live.analysis.fingerprint = 'repaired';
    live.technical_ratings.fingerprint = 'repaired';
    const io = dependencies({
      readLocal: vi.fn(async () => incomplete),
      request: vi.fn(async () => live),
    });

    await expect(loadAnalyticsSnapshot(identity, '1d', { dependencies: io })).resolves.toBe(live);
    expect(io.request).toHaveBeenCalledTimes(1);
    expect(io.writeLocal).toHaveBeenCalledTimes(1);
  });

  it('keeps the cached last-known-good value visible when a stale-data refresh fails', async () => {
    const stale = snapshot({ provenance: { ohlcv_fingerprint: 'fingerprint-1', instrument_id: identity, data_freshness: 'stale' } });
    const io = dependencies({
      readLocal: vi.fn(async () => stale),
      request: vi.fn(async () => { throw new Error('provider unavailable'); }),
    });
    const onCached = vi.fn();

    await expect(loadAnalyticsSnapshot(identity, '1d', { dependencies: io, onCached }))
      .rejects.toThrow('provider unavailable');
    expect(onCached).toHaveBeenCalledWith(stale);
    expect(io.writeLocal).not.toHaveBeenCalled();
  });

  it('does not start a live request after the selected instrument request is cancelled', async () => {
    let releaseRead!: (value: PreparedSnapshot | undefined) => void;
    const io = dependencies({
      readLocal: vi.fn((): Promise<PreparedSnapshot | undefined> =>
        new Promise((resolve) => { releaseRead = resolve; })),
    });
    const controller = new AbortController();
    const pending = loadAnalyticsSnapshot(identity, '1d', { dependencies: io, signal: controller.signal });
    controller.abort();
    releaseRead(undefined);

    await expect(pending).rejects.toMatchObject({ name: 'AbortError' });
    expect(io.request).not.toHaveBeenCalled();
    expect(io.writeLocal).not.toHaveBeenCalled();
  });

  it('continues with durable server data when browser storage is unavailable', async () => {
    const live = snapshot();
    const io = dependencies({
      readLocal: vi.fn(async () => { throw new Error('IndexedDB unavailable'); }),
      request: vi.fn(async () => live),
      writeLocal: vi.fn(async () => { throw new Error('browser quota exceeded'); }),
    });
    const warning = vi.spyOn(console, 'warn').mockImplementation(() => undefined);

    await expect(loadAnalyticsSnapshot(identity, '1d', { dependencies: io })).resolves.toBe(live);
    expect(io.request).toHaveBeenCalledTimes(1);
    expect(io.writeLocal).toHaveBeenCalledTimes(1);
    expect(warning).toHaveBeenCalledTimes(2);
    warning.mockRestore();
  });

  it('refreshes an intraday snapshot whose newest candle is older than its interval', async () => {
    // Flags still say fresh, but a 1m bar from two days ago must not be reused.
    const local = snapshot({
      interval: '1m',
      analysis: {
        fingerprint: 'fingerprint-1',
        is_stale: false,
        market: 'crypto',
        interval: '1m',
        as_of: '2026-11-22T10:00:00Z',
        candles: [{ close: 12 }],
      },
      provenance: {
        ohlcv_fingerprint: 'fingerprint-1',
        instrument_id: identity,
        data_freshness: 'fresh',
        latest_candle_timestamp: '2026-11-22T10:00:00Z',
      },
    });
    const live = snapshot({ interval: '1m' });
    const io = dependencies({
      readLocal: vi.fn(async () => local),
      request: vi.fn(async () => live),
    });
    const onCached = vi.fn();

    const loaded = await loadAnalyticsSnapshot(identity, '1m', { dependencies: io, onCached });

    expect(loaded).toBe(live);
    expect(onCached).toHaveBeenCalledWith(local);
    expect(io.request).toHaveBeenCalledTimes(1);
  });

  it('reuses an intraday snapshot whose newest candle is still current', async () => {
    const asOf = new Date(Date.now() - 30_000).toISOString();
    const local = snapshot({
      interval: '1m',
      analysis: {
        fingerprint: 'fingerprint-1',
        is_stale: false,
        market: 'crypto',
        interval: '1m',
        as_of: asOf,
        candles: [{ close: 12 }],
      },
      provenance: {
        ohlcv_fingerprint: 'fingerprint-1',
        instrument_id: identity,
        data_freshness: 'fresh',
        latest_candle_timestamp: asOf,
      },
    });
    const io = dependencies({ readLocal: vi.fn(async () => local) });

    await expect(loadAnalyticsSnapshot(identity, '1m', { dependencies: io })).resolves.toBe(local);
    expect(io.request).not.toHaveBeenCalled();
  });
});
