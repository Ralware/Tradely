import type { Settings } from './preferences';
import { createSmcCalculator } from './smc';
import { createSuperTrendCalculator } from './supertrend';
import { createSqueezeCalculator } from './squeezeMomentum';

const smcDefaults: Settings = {
  enabled: true, mode: 'Historical', style: 'Colored', candles: false,
  internal: true, internalBull: 'All', internalBear: 'All', internalBullColor: '#089981ff',
  internalBearColor: '#f23645ff', internalSize: 'Tiny', confluence: false,
  swing: true, swingBull: 'All', swingBear: 'All', swingBullColor: '#089981ff',
  swingBearColor: '#f23645ff', swingSize: 'Small', points: false, swingLength: 50, extremes: true,
  internalOB: true, internalCount: 5, swingOB: true, swingCount: 5, obFilter: 'ATR', mitigation: 'High/Low',
  internalBullOB: '#3179f533', internalBearOB: '#f77c8033', swingBullOB: '#1848cc33', swingBearOB: '#b2283333',
  equal: true, equalBars: 3, threshold: .1, equalSize: 'Tiny',
  gaps: true, auto: true, timeframe: 'Chart timeframe', bullGap: '#00ff684d', bearGap: '#ff00084d', extend: 1,
  daily: false, weekly: false, monthly: false, zones: true, premium: '#f2364533', equilibrium: '#878b9433', discount: '#08998133',
  stEnabled: true, stPeriod: 10, stSource: 'HL2', stMultiplier: 3, stWilder: true,
  stFrame: 'Chart timeframe', stWait: true, stSignals: true, stHighlight: true, stMarkers: true,
  stBull: '#28af78ff', stBear: '#f15461ff', stOpacity: 10, stWidth: 2,
};
const squeezeDefaults: Settings = {
  enabled: true, bbLength: 20, bbMultiplier: 2, kcLength: 20, kcMultiplier: 1.5,
  trueRange: true, compatibility: 'Corrected', positiveRising: '#268bffff', positiveFalling: '#28568bff',
  negativeFalling: '#e4e4e7ff', negativeRising: '#66666eff', squeezeOn: '#a1a1aaff',
  squeezeOff: '#e1e1e6ff', noSqueeze: '#268bffff', markers: true, markerWidth: 2,
};

export const researchIndicators = {
  superview_smc_v1: {
    name: 'SMC + SuperTrend', defaults: smcDefaults,
    createSmc: createSmcCalculator,
    createTrend: createSuperTrendCalculator,
    warmup: (config: Settings) => Math.max(200, Number(config.swingLength) + 1, Number(config.stPeriod) + 1),
  },
  superview_squeeze_v1: {
    name: 'Squeeze Momentum', defaults: squeezeDefaults, create: createSqueezeCalculator,
    warmup: (config: Settings) => Math.max(Number(config.bbLength), 2 * Number(config.kcLength) - 1,
      Number(config.kcLength) + Number(config.trueRange)),
  },
} as const;

export const lazyBearColors: Settings = {
  positiveRising: '#00ff00ff', positiveFalling: '#008000ff', negativeFalling: '#ff0000ff', negativeRising: '#800000ff',
  squeezeOn: '#63636bff', squeezeOff: '#808080ff', noSqueeze: '#0000ffff',
};
