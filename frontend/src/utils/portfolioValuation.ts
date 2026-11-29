import type { Position } from '../types/api';

export interface PositionValuation {
  marketValue: number;
  unrealizedPnl: number;
  returnPct: number | null;
}

/** Derive a position's display valuation from one price and authoritative ledger fields. */
export function valuePositionAtPrice(position: Position, price: number): PositionValuation {
  const quantity = position.absolute_quantity ?? Math.abs(position.quantity);
  const marketValue = price * quantity;
  const isShort = position.position_side === 'SHORT' || position.quantity < 0;
  const unrealizedPnl = isShort
    ? position.cost_basis - marketValue
    : marketValue - position.cost_basis;
  return {
    marketValue,
    unrealizedPnl,
    returnPct: position.cost_basis > 0
      ? unrealizedPnl * 100 / position.cost_basis
      : null,
  };
}
