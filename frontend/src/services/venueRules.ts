import type { VenueRules } from '../types/api';

export function readVenueRules(form: FormData, instrument_id: string): VenueRules | undefined {
  if (!form.has('venue')) return;
  const source = String(form.get('source') ?? '').trim();
  if (!source) throw new Error('Enter a source for the venue assumptions.');
  function amount(key: string) {
    const raw = form.get(key);
    const number = Number(raw);
    if (!raw || !Number.isFinite(number) || number < 0 || (!number && key !== 'min_notional'))
      throw new Error('Check the ' + key.replaceAll('_', ' ') + ' value.');
    return number;
  }
  const quantity_step = amount('quantity_step');
  const fractional = form.has('fractional');
  if (!fractional && !Number.isInteger(quantity_step)) throw new Error('Whole units require an integer quantity step.');
  const min_quantity = amount('min_quantity');
  const max_quantity = form.get('max_quantity') ? amount('max_quantity') : null;
  if (max_quantity !== null && max_quantity < min_quantity) throw new Error('Maximum quantity is below the minimum.');
  return { instrument_id, source, quantity_step, fractional, min_quantity, max_quantity,
    min_notional: amount('min_notional'), price_tick: amount('price_tick'), short_allowed: form.has('short_allowed') };
}
