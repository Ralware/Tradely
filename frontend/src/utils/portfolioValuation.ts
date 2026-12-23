import type { Position, TradingRules } from '../types/api';

export interface PositionValuation {
  marketValue: number;
  unrealizedPnl: number;
  returnPct: number | null;
}

type Decimal = { units: bigint; scale: number };

function decimal(value: string): Decimal {
  const [mantissa, exponent = '0'] = value.toLowerCase().split('e');
  const [whole, fraction = ''] = mantissa.split('.');
  const scale = fraction.length - Number(exponent);
  const units = BigInt(whole + fraction);
  return scale < 0 ? { units: units * 10n ** BigInt(-scale), scale: 0 } : { units, scale };
}

function difference(left: Decimal, right: Decimal): Decimal {
  const scale = Math.max(left.scale, right.scale);
  const [a, b] = [left, right].map(value => value.units * 10n ** BigInt(scale - value.scale));
  return { units: a - b, scale };
}

function display(value: Decimal): number {
  return Number(`${value.units}e-${value.scale}`);
}

/** Derive a position's display valuation from one price and authoritative ledger fields. */
export function valuePositionAtPrice(position: Position, price: number, exactPrice?: string): PositionValuation {
  const quantity = position.absolute_quantity ?? Math.abs(position.quantity);
  const priceValue = decimal(exactPrice ?? String(price));
  const size = decimal(position.quantity_decimal ?? String(quantity));
  const basis = decimal(position.cost_basis_decimal ?? String(position.cost_basis));
  const mark = { units: priceValue.units * size.units, scale: priceValue.scale + size.scale };
  const marketValue = display(mark);
  const isShort = position.direction === 'SHORT' || position.position_side === 'SHORT' || position.quantity < 0;
  const unrealizedPnl = display(isShort ? difference(basis, mark) : difference(mark, basis));
  return {
    marketValue,
    unrealizedPnl,
    returnPct: basis.units > 0n
      ? unrealizedPnl * 100 / display(basis)
      : null,
  };
}

export function estimatePositionSize(amount: string, marketPrice: string, rules: TradingRules) {
  if (rules.quantity_step <= 0) return null;
  try {
    const budget = decimal(amount);
    const price = decimal(marketPrice);
    const step = decimal(String(rules.quantity_step));
    const stepNotional = { units: price.units * step.units, scale: price.scale + step.scale };
    if (budget.units <= 0n || stepNotional.units <= 0n) return null;
    const scale = Math.max(budget.scale, stepNotional.scale);
    const budgetUnits = budget.units * 10n ** BigInt(scale - budget.scale);
    const stepUnits = stepNotional.units * 10n ** BigInt(scale - stepNotional.scale);
    const steps = budgetUnits / stepUnits;
    const quantity = display({ units: steps * step.units, scale: step.scale });
    const notional = display({ units: steps * stepNotional.units, scale: stepNotional.scale });
    return quantity >= rules.min_quantity && notional >= rules.min_notional
      && (rules.max_quantity === null || quantity <= rules.max_quantity)
      ? { quantity, notional } : null;
  } catch (error) {
    if (!(error instanceof SyntaxError || error instanceof RangeError)) throw error;
    return null;
  }
}

// Ledger snapshots are immutable. Keep only the most recent mark per position,
// leaving expiry and currency checks to the caller on every observation.
const marks = new WeakMap<Position, { price: number; exact?: string; value: PositionValuation }>();

export function latestValuation(position: Position, price: number, exact?: string) {
  const previous = marks.get(position);
  if (previous && previous.price === price && previous.exact === exact) return previous.value;
  const value = valuePositionAtPrice(position, price, exact);
  marks.set(position, { price, exact, value });
  return value;
}
