import schema from './indicatorSchema.generated.json';
import type { Field, ResearchIndicatorId, Settings } from './preferences';

export const researchKinds = ['superview_smc_v1', 'superview_squeeze_v1'] as const;
const enabled: Field = { key: 'enabled', label: 'Enabled', group: 'General', default: true, type: 'boolean' };

export const originalSmcFields = schema.fields.smc as Field[];
export const researchFields = Object.fromEntries(researchKinds.map(kind => [kind, [
  enabled, ...(schema.fields[kind] as Field[]).map(field => field.group === 'Smart Money Concepts'
    ? { ...field, group: 'General' } : field),
]])) as Record<ResearchIndicatorId, Field[]>;

export function researchDefaults(kind: ResearchIndicatorId): Settings {
  return Object.fromEntries(researchFields[kind].map(field => [field.key, field.default]));
}

function object(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : undefined;
}

function valid(field: Field, value: unknown): boolean {
  switch (field.type) {
    case 'boolean': return typeof value === 'boolean';
    case 'color': return typeof value === 'string' && /^#[a-f\d]{8}$/i.test(value);
    case 'select': return typeof value === 'string' && Boolean(field.options?.includes(value));
    case 'number': return typeof value === 'number' && Number.isFinite(value)
      && value >= field.min! && value <= field.max! && (field.step !== 1 || Number.isInteger(value));
  }
}

export function parseSettings(kind: ResearchIndicatorId, candidate: unknown): Settings {
  const values = object(candidate);
  if (!values) throw new Error('Missing values for ' + kind + '.');
  const fields = researchFields[kind];
  const invalid = fields.find(field => !valid(field, values[field.key]));
  if (invalid) throw new Error('Invalid or missing setting in ' + kind + ' for ' + invalid.label + '.');
  return Object.fromEntries(fields.map(field => [field.key, values[field.key]])) as Settings;
}

// A running API can still advertise the previous display defaults until restart.
const previousDefaults = new Map<string, unknown>([
  ['stEnabled', true], ['squeezeOn', '#a1a1aaff'], ['squeezeOff', '#e1e1e6ff'],
]);

export function parseResearchPreferences(payload: unknown): Record<ResearchIndicatorId, Settings> {
  const root = object(payload);
  const fields = object(root?.fields);
  const values = object(root?.values);
  if (root?.research_schema_version !== undefined && root.research_schema_version !== schema.version) {
    throw new Error('The backend uses an unsupported SuperView settings schema.');
  }
  for (const kind of researchKinds) {
    const server = fields?.[kind];
    const local = schema.fields[kind];
    if (!Array.isArray(server) || server.length !== local.length || local.some(field => {
      const remote = server.map(object).find(row => row?.key === field.key);
      return !remote || Object.entries(field).some(([name, value]) => {
        if (name === 'default' && previousDefaults.has(field.key) && remote[name] === previousDefaults.get(field.key)) return false;
        return JSON.stringify(remote[name]) !== JSON.stringify(value);
      });
    })) {
      throw new Error('The backend returned missing or incompatible fields for ' + kind + '.');
    }
  }
  return {
    superview_smc_v1: parseSettings('superview_smc_v1', values?.superview_smc_v1),
    superview_squeeze_v1: parseSettings('superview_squeeze_v1', values?.superview_squeeze_v1),
  };
}
