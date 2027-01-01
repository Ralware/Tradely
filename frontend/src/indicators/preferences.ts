import { apiRequest } from '../services/api';

export type ResearchIndicatorId = 'superview_smc_v1' | 'superview_squeeze_v1';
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
export const preferencesPath = '/api/indicator-preferences';

export const savePreferences = (kind: ResearchIndicatorId, changes: Settings) =>
  apiRequest<Settings>(preferencesPath + '/' + kind, {
    method: 'POST', body: { changes, initialize: false },
  });
