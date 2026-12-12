import { apiRequest } from '../services/api';

export type ResearchIndicatorId = 'superview_smc_v1' | 'superview_squeeze_v1';
export type IndicatorId = 'smc' | 'mlma' | 'legacy' | ResearchIndicatorId;
export type Setting = boolean | number | string;
export type Settings = Record<string, Setting>;
export interface Field {
  key: string;
  label: string;
  group: string;
  default: Setting;
  type: 'boolean' | 'number' | 'select' | 'color';
  options?: string[];
  min?: number;
  max?: number;
  step?: number;
}
export interface Preferences {
  values: Record<IndicatorId, Settings>;
  fields: Record<IndicatorId, Field[]>;
  stored: IndicatorId[];
}
export const preferencesPath = '/api/indicator-preferences';

export const getPreferences = (signal?: AbortSignal) =>
  apiRequest<Preferences>(preferencesPath, { signal });

export const savePreferences = (kind: IndicatorId, changes: Settings, initialize = false) =>
  apiRequest<Settings>(preferencesPath + '/' + kind, {
    method: 'POST', body: { changes, initialize },
  });
