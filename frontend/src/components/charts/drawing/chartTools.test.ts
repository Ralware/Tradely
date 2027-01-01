import { describe, expect, it } from 'vitest';
import { sessionDefaults, sessionSpans } from './chartSessions';
import { decodeDrawings, defaultStyle, drawingBasis, drawingHistory, drawingsInScope, positionMetrics, type Drawing } from './drawingStore';
import { replayDrawingsAt } from './useChartDrawings';
import { crossedAlert } from './usePriceAlerts';
import { estimateVolumeProfile } from './volumeProfile';
import type { ReconciledCandle } from '../candleReconcile';

const basis = drawingBasis({ provider_id: 'binance', provider_symbol: 'BTCUSDT', adjustment_mode: 'raw',
  session_policy: 'continuous', action_basis_revision: 0, dataset_revision: 3,
  price_basis_status: 'verified', aggregation_version: 'calendar-v1' });
const scope = { instrumentId: 'crypto:BINANCE:BTCUSDT', timeframe: '2h', basis };
const draft: Drawing = { ...scope, id: 'saved', kind: 'trend', anchors: [{ time: 1, price: 10 }, { time: 2, price: 15 }],
  style: defaultStyle('trend'), visible: true, locked: false, text: '', createdAt: 12, modifiedAt: 12, layer: 1 };

function candle(timestamp: string, low: number, high: number, volume: number | null): ReconciledCandle {
  return { timestamp, time: Date.parse(timestamp) / 1000, open: low, high, low, close: high, volume, status: 'final' };
}

describe('chart drawings', () => {
  it('validates disk data and separates listing, basis, timeframe and replay scopes', () => {
    const bars = decodeDrawings(JSON.stringify({ version: 1, items: [draft, draft,
      { ...draft, id: 'damaged', anchors: [] }, { ...draft, id: 'replay', replayId: 'ephemeral' }] }));
    expect(bars).toEqual([draft]);
    expect(drawingsInScope(bars, scope)).toEqual([draft]);
    expect(drawingsInScope(bars, { ...scope, instrumentId: 'crypto:KRAKEN:BTCUSDT' })).toEqual([]);
    expect(drawingsInScope(bars, { ...scope, basis: 'adjusted' })).toEqual([]);
    expect(drawingsInScope(bars, { ...scope, timeframe: '4h' })).toEqual([]);
    expect(drawingsInScope(bars, { ...scope, replayId: 'ephemeral' }, 8000)).toEqual([]);
  });

  it('undoes and redoes drawing edits', () => {
    const before = { past: [], current: [draft], future: [] };
    const lost = drawingHistory(before, { type: 'replace', drawings: [] });
    const undo = drawingHistory(lost, { type: 'undo' });
    expect(undo.current).toEqual([draft]);
    expect(drawingHistory(undo, { type: 'redo' }).current).toEqual([]);
  });

  it('rewinds replay drawing edits, creation and deletion at their observed close', () => {
    const item = { ...draft, replayId: 'one', observedAt: 2500 };
    const edit = { ...item, text: 'later', observedAt: 4000 };
    const events = [{ at: 2500, id: item.id, item }, { at: 4000, id: item.id, item: edit }, { at: 6000, id: item.id, item: null }];
    expect(replayDrawingsAt(events, 2000)).toEqual([]);
    expect(replayDrawingsAt(events, 3900)).toEqual([item]);
    expect(replayDrawingsAt(events, 4000)).toEqual([edit]);
    expect(replayDrawingsAt(events, 6000)).toEqual([]);
    expect(drawingsInScope([item, { ...edit, id: 'future', anchors: [{ time: 7, price: 10 }] }],
      { ...scope, replayId: 'one' }, 4100)).toEqual([item]);
  });

  it('computes orientation, distance and unlevered percentages for research positions', () => {
    expect(positionMetrics('long', 100, 95, 120)).toEqual({ risk: 5, reward: 20, ratio: 4, riskPercent: 5, rewardPercent: 20 });
    expect(positionMetrics('short', 100, 110, 80)).toEqual({ risk: 10, reward: 20, ratio: 2, riskPercent: 10, rewardPercent: 20 });
    expect(positionMetrics('short', 100, 95, 80)).toBeNull();
    expect(positionMetrics('long', 100, 100, 120)).toBeNull();
  });
});

describe('native chart studies', () => {
  it('distributes uniform range volume, conserves volume, finds POC and expands a contiguous value area', () => {
    const rows = [candle('2026-01-12T00:00:00Z', 100, 104, 80), candle('2026-01-12T01:00:00Z', 101, 102.5, 30)];
    const result = estimateVolumeProfile(rows, 4, 70)!;
    expect(result.buckets.map(row => row.volume)).toEqual([20, 40, 30, 20]);
    expect(result).toMatchObject({ volume: 110, observations: 2, poc: 101.5, val: 100, vah: 103 });
    expect(estimateVolumeProfile(rows.slice(0, 1), 4, 70)?.volume).toBe(80);
  });

  it('treats missing and zero reported volume as no profile evidence', () => {
    expect(estimateVolumeProfile([candle('2026-01-12T00:00:00Z', 100, 100, null)], 40, 70)).toBeNull();
    expect(estimateVolumeProfile([candle('2026-01-12T00:00:00Z', 100, 100, 0)], 40, 70)).toBeNull();
    const point = estimateVolumeProfile([candle('2026-01-12T00:00:00Z', 100, 100, 10)], 40, 70);
    expect(point?.volume).toBe(10);
    expect(point?.buckets.filter(bucket => bucket.volume).length).toBe(1);
  });

  it('uses IANA DST and distinguishes exchange opening from holidays and lunch breaks', () => {
    const rows = ['2026-01-12T13:30:00Z', '2026-01-12T14:30:00Z', '2026-07-13T13:30:00Z', '2026-07-13T14:30:00Z']
      .map(time => candle(time, 100, 104, 80));
    const settings = { ...sessionDefaults, rules: [{ ...sessionDefaults.rules[2] }] };
    expect(sessionSpans(rows, settings, []).map(span => [span.start, span.end]))
      .toEqual([[rows[1].time, rows[1].time], [rows[2].time, rows[3].time]]);
    const exchange = { ...sessionDefaults, rules: [{ ...sessionDefaults.rules[3], enabled: true }] };
    expect(sessionSpans(rows, exchange, [{ start: rows[2].time, end: rows[3].time }]).map(item => item.start))
      .toEqual([rows[2].time]);
  });

  it('triggers only a directed threshold crossing including an exact previous touch', () => {
    expect(crossedAlert('above', 100, 100, 101)).toBe(true);
    expect(crossedAlert('above', 100, 99, 100)).toBe(false);
    expect(crossedAlert('above', 100, 101, 105)).toBe(false);
    expect(crossedAlert('below', 100, 100, 99)).toBe(true);
    expect(crossedAlert('below', 100, 99, 98)).toBe(false);
  });
});
