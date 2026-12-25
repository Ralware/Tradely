import { describe, expect, it } from 'vitest';
import { backtestResultStatus } from './backtestStatus';

const result = { request_fingerprint: 'v1:' + 'a'.repeat(64), local_series_revision: 3 };
const state = { archived: false, running: false, cancelled: false, failed: false, validDraft: true };

describe('backtest result status', () => {
  it('requires a matching canonical request before marking a result current', () => {
    expect(backtestResultStatus(result, result, state)).toEqual({ title: 'Backtest result' });
    expect(backtestResultStatus(result, undefined, state).title).toEqual('Previous backtest result');
    expect(backtestResultStatus(result, result, { ...state, validDraft: false }).detail).toMatch(/Configuration changed/);
    expect(backtestResultStatus(result, { ...result, request_fingerprint: 'v1:' + 'b'.repeat(64) }, state).detail)
      .toMatch(/Configuration changed/);
    expect(backtestResultStatus({}, result, state).detail).toMatch(/no verified request fingerprint/);
  });

  it('distinguishes changes to the retained series from changes to the draft', () => {
    expect(backtestResultStatus(result, { ...result, local_series_revision: 4 }, state).detail)
      .toMatch(/historical series changed/);
    expect(backtestResultStatus(result, { ...result, local_series_revision: 2 }, state).title)
      .toEqual('Backtest result');
  });

  it.each([
    ['running', /simulation is running/], ['cancelled', /simulation was cancelled/],
    ['failed', /simulation failed/],
  ] as const)('keeps the last completed result visible when the latest run is %s', (phase, detail) => {
    expect(backtestResultStatus(result, result, { ...state, [phase]: true })).toEqual({
      title: 'Previous backtest result', detail: expect.stringMatching(detail),
    });
  });

  it('identifies a deliberate archive reopen even when the draft differs', () => {
    expect(backtestResultStatus({}, undefined, { ...state, archived: true, validDraft: false }))
      .toEqual({ title: 'Archived backtest result' });
  });
});
