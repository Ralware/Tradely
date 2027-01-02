import { describe, expect, it } from 'vitest';
import schema from './indicatorSchema.generated.json';
import { parseResearchPreferences, parseSettings, researchDefaults } from './researchSettings';

function response() {
  return {
    research_schema_version: schema.version,
    fields: structuredClone(schema.fields),
    values: {
      superview_smc_v1: researchDefaults('superview_smc_v1'),
      superview_squeeze_v1: researchDefaults('superview_squeeze_v1'),
    },
  };
}

describe('SuperView settings contract', () => {
  it('accepts complete responses and exposes every editable default', () => {
    const data = response();
    expect(parseResearchPreferences(data)).toEqual(data.values);
    expect(parseResearchPreferences(data).superview_smc_v1).toMatchObject({ dailyColor: '#2157f3ff', stPeriod: 10 });
  });

  it('keeps user choices while a running API advertises the preceding display defaults', () => {
    const data = response();
    expect(data.values.superview_smc_v1.stEnabled).toBe(false);
    expect(data.values.superview_squeeze_v1).toMatchObject({ squeezeOn: '#a1a1aa00', squeezeOff: '#e1e1e600' });
    const trend = data.fields.superview_smc_v1.find(field => field.key === 'stEnabled')!;
    trend.default = true;
    data.values.superview_smc_v1.stEnabled = true;
    expect(parseResearchPreferences(data)).toEqual(data.values);
    trend.default = 'invalid';
    expect(() => parseResearchPreferences(data)).toThrow('incompatible');
  });

  it('rejects an older backend and packages with missing definitions or values', () => {
    expect(() => parseResearchPreferences({ fields: { legacy: [] }, values: { legacy: {} } })).toThrow('incompatible');
    const data = response();
    data.fields.superview_smc_v1.pop();
    expect(() => parseResearchPreferences(data)).toThrow('superview_smc_v1');
    const incomplete = response();
    delete incomplete.values.superview_squeeze_v1.kcLength;
    expect(() => parseResearchPreferences(incomplete)).toThrow('KC Length');
  });

  it('rejects invalid values and unknown schema versions', () => {
    expect(() => parseSettings('superview_smc_v1', { ...researchDefaults('superview_smc_v1'), stPeriod: 2.5 })).toThrow('ATR Period');
    expect(() => parseSettings('superview_squeeze_v1', { ...researchDefaults('superview_squeeze_v1'), noSqueeze: '#BLUE' })).toThrow('No Squeeze');
    expect(() => parseResearchPreferences({ ...response(), research_schema_version: 42 })).toThrow('unsupported');
  });
});
