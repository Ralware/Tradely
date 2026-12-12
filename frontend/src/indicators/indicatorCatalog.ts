import type { Field, ResearchIndicatorId, Settings } from './preferences';
import { parseSettings, researchKinds } from './researchSettings';

type Group = 'Research' | 'Price overlays' | 'Oscillators' | 'Comparison' | 'Chart plugins';
interface Definition { name: string; search?: string; group: Group; fields: readonly Field[] }

const length = (period: number, label = 'Length', key = 'length', min = 1): Field => ({
  key, label, group: 'Inputs', default: period, type: 'number', min, max: 500, step: 1,
});
const color = (value = '#58b8f9ff'): Field => ({ key: 'color', label: 'Color', group: 'Style', default: value, type: 'color' });
const basic = (name: string, group: Group, fields: Field[], search?: string): Definition => ({
  name, group, fields: [...fields, color()], search,
});

export const indicatorCatalog = {
  superview_smc_v1: { name: 'SMC + SuperTrend', search: 'smart money concepts liquidity market structure', group: 'Research', fields: [] },
  superview_squeeze_v1: { name: 'Squeeze Momentum', search: 'lazybear squeeze histogram', group: 'Research', fields: [] },
  sma: basic('SMA', 'Price overlays', [length(20)], 'simple moving average'),
  ema: basic('EMA', 'Price overlays', [length(20)], 'exponential moving average'),
  bollinger: basic('Bollinger Bands', 'Price overlays', [length(20, 'Length', 'length', 2), {
    key: 'multiplier', label: 'Standard deviations', group: 'Inputs', default: 2, type: 'number', min: .1, max: 10, step: .1,
  }], 'bb volatility'),
  vwap: basic('VWAP', 'Price overlays', [], 'volume weighted average price session'),
  volume: basic('Volume', 'Oscillators', [], 'vol histogram'),
  rsi: basic('RSI', 'Oscillators', [length(14)], 'relative strength index wilder'),
  macd: basic('MACD', 'Oscillators', [length(12, 'Fast length', 'fast'), length(26, 'Slow length', 'slow', 2), length(9, 'Signal length', 'signal')], 'moving average convergence divergence'),
  atr: basic('ATR', 'Oscillators', [length(14)], 'average true range wilder'),
  momentum: basic('Momentum', 'Oscillators', [length(10)], 'mom difference'),
  roc: basic('Rate of change', 'Oscillators', [length(10)], 'roc percent momentum'),
  percentage: basic('Percentage change', 'Oscillators', [], 'return percentage change since first candle'),
  correlation: basic('Correlation', 'Comparison', [length(20, 'Return pairs', 'length', 2)], 'pearson returns'),
  ratio: basic('Ratio', 'Comparison', [], 'comparative price ratio'),
  spread: basic('Spread', 'Comparison', [], 'comparative price difference'),
  volumeProfile: { name: 'Volume profile', group: 'Chart plugins', fields: [] },
  sessionHighlighting: { name: 'Session highlighting', group: 'Chart plugins', fields: [] },
} satisfies Record<string, Definition>;

export type CatalogId = keyof typeof indicatorCatalog;
export type PluginId = 'volumeProfile' | 'sessionHighlighting';
export type StudyId = Exclude<CatalogId, ResearchIndicatorId | PluginId>;
export const catalogIds = Object.keys(indicatorCatalog) as CatalogId[];
export const studyIds = catalogIds.filter((id): id is StudyId => indicatorCatalog[id].fields.length > 0);
export const comparisonIds = ['correlation', 'ratio', 'spread'] as const;
export const isResearchId = (id: CatalogId): id is ResearchIndicatorId => (researchKinds as readonly CatalogId[]).includes(id);
export const isStudyId = (id: CatalogId): id is StudyId => studyIds.includes(id as StudyId);

export interface CatalogEntry { enabled: boolean; visible: boolean; values: Settings }
export type CatalogEntries = Record<CatalogId, CatalogEntry>;
export interface ComparisonInstrument { id: string; symbol: string; currency: string }
export interface CatalogLayout { entries: CatalogEntries; comparison?: ComparisonInstrument }
export interface CatalogPreset extends CatalogLayout { name: string; research: Record<ResearchIndicatorId, Settings> }
export interface CatalogStore extends CatalogLayout { version: 1; presets: CatalogPreset[] }
export const catalogStorageKey = 'tradely.superview.indicators.v1';

function object(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : undefined;
}

export function defaultEntry(id: CatalogId): CatalogEntry {
  return { enabled: isResearchId(id), visible: true,
    values: Object.fromEntries(indicatorCatalog[id].fields.map(field => [field.key, field.default])) };
}

export function validateStudySettings(id: StudyId, values: unknown): Settings {
  const data = object(values);
  const fields = indicatorCatalog[id].fields;
  const invalid = fields.find(field => {
    const value = data?.[field.key];
    if (field.type === 'color') return typeof value !== 'string' || !/^#[a-f\d]{8}$/i.test(value);
    return typeof value !== 'number' || !Number.isFinite(value) || value < field.min! || value > field.max!
      || (field.step === 1 && !Number.isInteger(value));
  });
  if (invalid) throw new Error(invalid.label + ' is invalid.');
  if (id === 'macd' && Number(data?.fast) >= Number(data?.slow)) throw new Error('MACD fast length must be shorter than slow length.');
  return Object.fromEntries(fields.map(field => [field.key, data![field.key]])) as Settings;
}

function parseLayout(source?: Record<string, unknown>): CatalogLayout {
  const rawEntries = object(source?.entries);
  const entries = Object.fromEntries(catalogIds.map(id => {
    const fallback = defaultEntry(id);
    const raw = object(rawEntries?.[id]);
    if (!raw) return [id, fallback];
    let values = fallback.values;
    if (isStudyId(id)) {
      try { values = validateStudySettings(id, raw.values); } catch { /* Fall back on incompatible settings. */ }
    }
    return [id, { enabled: isResearchId(id) || raw.enabled === true, visible: raw.visible !== false, values }];
  })) as CatalogEntries;
  const raw = object(source?.comparison);
  const comparison = typeof raw?.id === 'string' && raw.id.length > 0 && raw.id.length < 256
    && typeof raw.symbol === 'string' && raw.symbol.length > 0 && raw.symbol.length < 100
    && typeof raw.currency === 'string' && raw.currency.length < 32
    ? { id: raw.id, symbol: raw.symbol, currency: raw.currency } : undefined;
  return { entries, comparison };
}

export function parseCatalog(raw: string | null): CatalogStore {
  let data: Record<string, unknown> | undefined;
  try { data = object(JSON.parse(raw ?? 'null')); } catch { /* Fall back on corrupt storage. */ }
  if (data?.version !== 1) return { version: 1, ...parseLayout(), presets: [] };
  const presets: CatalogPreset[] = [];
  for (const item of Array.isArray(data.presets) ? data.presets.slice(0, 20) : []) {
    const preset = object(item);
    const research = object(preset?.research);
    if (typeof preset?.name !== 'string' || !preset.name.trim() || preset.name.length > 50) continue;
    try {
      presets.push({ name: preset.name, ...parseLayout(preset), research: {
        superview_smc_v1: parseSettings('superview_smc_v1', research?.superview_smc_v1),
        superview_squeeze_v1: parseSettings('superview_squeeze_v1', research?.superview_squeeze_v1),
      } });
    } catch { /* Ignore incompatible presets. */ }
  }
  return { version: 1, ...parseLayout(data), presets };
}
