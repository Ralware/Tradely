import type { Position, PositionDirection, Transaction } from '../types/api';

export const positionLabels = {
  positions: 'Open Positions',
  history: 'Position History',
  size: 'Position Size',
  averageEntry: 'Average Entry Price',
  entryNotional: 'Entry Notional',
  marketPrice: 'Market Price',
  currentNotional: 'Current Notional',
  totalOpened: 'Total Opened',
  totalClosed: 'Total Closed',
  entryFees: 'Entry Fees',
  exitFees: 'Exit Fees',
  totalFees: 'Total Fees',
  unrealized: 'Unrealized P&L',
  realized: 'Realized P&L',
  unrealizedReturn: 'Unrealized Return (%)',
};

export function directionLabel(direction: PositionDirection): 'Long' | 'Short' {
  return direction === 'LONG' ? 'Long' : 'Short';
}

export function directionOf(position: Position): PositionDirection {
  return position.direction ?? position.position_side ?? (position.quantity < 0 ? 'SHORT' : 'LONG');
}

export function positionIdentity(position: Position): string {
  return position.position_id ?? [position.instrument_id, directionOf(position), position.currency].join('@');
}

export function positionActivity(transaction: Transaction) {
  const legacy = transaction.intent ?? transaction.side;
  const direction = transaction.direction ?? (legacy === 'SELL_SHORT' || legacy === 'BUY_TO_COVER' ? 'SHORT' : 'LONG');
  const close = transaction.action ? transaction.action === 'CLOSE' : legacy === 'SELL' || legacy === 'BUY_TO_COVER';
  return { direction, close, action: close ? 'Close' : transaction.activity === 'INCREASE' ? 'Increase' : 'Open' };
}
