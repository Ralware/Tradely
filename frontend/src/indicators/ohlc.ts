import type { ReconciledCandle } from '../components/charts/candleReconcile';

export function trueRange(bar: Pick<ReconciledCandle, 'high' | 'low'>, previous?: number): number {
  return previous === undefined ? bar.high - bar.low
    : Math.max(bar.high - bar.low, Math.abs(bar.high - previous), Math.abs(bar.low - previous));
}

export function sameOhlc(before: ReconciledCandle, next: ReconciledCandle): boolean {
  return before === next || (before.time === next.time && before.status === next.status
    && before.open === next.open && before.high === next.high && before.low === next.low
    && before.close === next.close && before.expected_close_at === next.expected_close_at);
}
