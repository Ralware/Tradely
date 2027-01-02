import { apiRequest } from '../services/api';
import { validate, type Query } from './query';
import type { Instrument } from '../types/api';
export type Preset = {
  id: string;
  version: 1;
  name: string;
  query: Query;
  favorite: boolean;
  alert: boolean;
  cooldown: number;
};
export const path = '/api/screener/presets';
export function checkPreset(p: Preset) {
  if (
    p?.version !== 1 ||
    typeof p.name !== 'string' ||
    !p.name.trim() ||
    p.name.length > 80 ||
    typeof p.id !== 'string' ||
    !/^[a-zA-Z0-9-]{1,64}$/.test(p.id) ||
    typeof p.alert !== 'boolean' ||
    typeof p.favorite !== 'boolean' ||
    !Number.isInteger(p.cooldown) ||
    p.cooldown < 0 ||
    p.cooldown > 10080
  )
    throw Error('Invalid preset or cooldown');
  validate(p.query);
  return p;
}
export async function catalogue(signal: AbortSignal) {
  const items = new Map<string, Instrument>();
  let offset: number | null = 0;
  while (offset !== null) {
    const page: { items: Instrument[]; next: number | null } = await apiRequest('/api/screener/catalogue', {
      signal,
      query: { offset },
    });
    for (const i of page.items) items.set(i.instrument_id, i);
    offset = page.next;
  }
  return [...items.values()];
}
const historyKey = 'tradely.screener.recent.v1';
export function recent(): Query[] {
  try {
    return (JSON.parse(localStorage.getItem(historyKey) ?? '[]') as Query[]).slice(0, 8).map((q) => validate(q));
  } catch {
    return [];
  }
}
export function remember(q: Query) {
  try {
    localStorage.setItem(
      historyKey,
      JSON.stringify([q, ...recent().filter((x) => JSON.stringify(q) !== JSON.stringify(x))].slice(0, 8))
    );
  } catch {
    /* Storage may be disabled. */
  }
}
