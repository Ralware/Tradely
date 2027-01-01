import { describe, expect, it } from 'vitest';
import { needleAngle } from './TechnicalDistribution';
import { verifiedRatings } from './Technicals';
import { ANALYTICS_SCHEMA_VERSION } from '../../services/datasetIdentity';

const id = 'global:NASDAQ:TEST';
const interval = '1d';

function snapshot() {
  const fingerprint = 'verified-series';
  const oscillators = { sell: 0, neutral: 0, buy: 1, available: 1, unavailable: 0, total: 1, action: 'Strong Buy', score: 1 };
  const moving = { sell: 0, neutral: 0, buy: 0, available: 0, unavailable: 1, total: 1, action: '-', score: null };
  return {
    schema_version: ANALYTICS_SCHEMA_VERSION, fingerprint, interval, generated_at: new Date().toISOString(),
    provenance: { ohlcv_fingerprint: fingerprint, instrument_id: id, provider_id: 'test', provider_symbol: 'TEST',
      adjustment_mode: 'unadjusted', session_policy: 'regular', aggregation_version: 'native',
      dataset_revision: 1, action_basis_revision: 0, price_basis_status: 'verified' },
    analysis: { fingerprint, candles: [{}] },
    indicator_series: { fingerprint, series: [{}] },
    technical_ratings: {
      fingerprint, instrument: { instrument_id: id }, interval,
      source_name: 'TradingView TechnicalRating', source_version: 'v3 · Pine Script v6',
      summary: { oscillators, moving_averages: moving, overall: { ...oscillators, unavailable: 1, total: 2 } },
      oscillators: [{ action: 'Buy' }], moving_averages: [{ action: 'Unavailable' }],
    },
  };
}

describe('technical snapshot presentation', () => {
  it('maps normalized scores to a semicircle without fabricating missing readings', () => {
    expect([-1, -0.5, 0, 0.5, 1, null, NaN, 2].map(needleAngle)).toEqual([-90, -45, 0, 45, 90, null, null, null]);
  });
  it('uses the backend response verbatim and distinguishes missing votes', () => {
    const data = snapshot();
    expect(verifiedRatings(data, id, interval)).toBe(data.technical_ratings);
    data.technical_ratings.summary.overall.neutral++;
    expect(() => verifiedRatings(data, id, interval)).toThrow();
  });
  it('rejects mismatched listings, intervals, fingerprints and conventional ratings', () => {
    const data = snapshot();
    expect(() => verifiedRatings(data, 'global:NYSE:TEST', interval)).toThrow();
    expect(() => verifiedRatings(data, id, '1h')).toThrow();
    data.technical_ratings.fingerprint = 'different';
    expect(() => verifiedRatings(data, id, interval)).toThrow();
    const conventional = snapshot();
    conventional.technical_ratings.source_name = 'Conventional';
    expect(() => verifiedRatings(conventional, id, interval)).toThrow();
  });
});
