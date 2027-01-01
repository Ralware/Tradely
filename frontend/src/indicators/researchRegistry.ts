import { researchDefaults } from './researchSettings';
import type { Settings } from './preferences';
import { createSmcCalculator } from './smc';
import { createSuperTrendCalculator } from './supertrend';
import { createSqueezeCalculator } from './squeezeMomentum';

export const researchIndicators = {
  superview_smc_v1: {
    name: 'SMC + SuperTrend', defaults: researchDefaults('superview_smc_v1'),
    createSmc: createSmcCalculator,
    createTrend: createSuperTrendCalculator,
    warmup: (config: Settings) => Math.max(200, Number(config.swingLength) + 1, Number(config.stPeriod) + 1),
  },
  superview_squeeze_v1: {
    name: 'Squeeze Momentum', defaults: researchDefaults('superview_squeeze_v1'), create: createSqueezeCalculator,
    warmup: (config: Settings) => Math.max(Number(config.bbLength), 2 * Number(config.kcLength) - 1,
      Number(config.kcLength) + Number(config.trueRange)),
  },
} as const;

export const lazyBearColors: Settings = {
  positiveRising: '#00ff00ff', positiveFalling: '#008000ff', negativeFalling: '#ff0000ff', negativeRising: '#800000ff',
  squeezeOn: '#63636bff', squeezeOff: '#808080ff', noSqueeze: '#0000ffff',
};
