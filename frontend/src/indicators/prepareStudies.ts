import type { Candle, Market } from '../types/api';
import type { Settings } from './preferences';
import { researchIndicators } from './researchRegistry';

// Shared study factory. Headless execution skips only the drawing collector.
export function createStudies(timeframe: string, market: Market, exchange: string, smc: Settings, squeeze: Settings,
  headless = false) {
  const calcSmc = smc.enabled ? researchIndicators.superview_smc_v1.createSmc(smc, timeframe, market, {
    exchange, headless, confirmedGapsOnly: true, previousSameTimeframeLevels: true, configurableZoneOpacity: true,
  }) : null;
  const calcTrend = smc.enabled && smc.stEnabled ? researchIndicators.superview_smc_v1.createTrend({
    atrPeriod: Number(smc.stPeriod), source: String(smc.stSource), multiplier: Number(smc.stMultiplier),
    wilder: Boolean(smc.stWilder), timeframe: String(smc.stFrame), waitForClose: Boolean(smc.stWait),
  }, timeframe, market, exchange) : null;
  const calcSqueeze = squeeze.enabled ? researchIndicators.superview_squeeze_v1.create({
    bbLength: Number(squeeze.bbLength), bbMultiplier: Number(squeeze.bbMultiplier), kcLength: Number(squeeze.kcLength),
    kcMultiplier: Number(squeeze.kcMultiplier), trueRange: Boolean(squeeze.trueRange), compatibility: String(squeeze.compatibility),
  }) : null;
  return { calcSmc, calcTrend, calcSqueeze };
}

// One released chart, keyed weakly so eviction of the underlying history also
// releases the studies. Never retain a chart, canvas, subscription or replay.
type Released = { key: string; studies: ReturnType<typeof createStudies> };
let released = new WeakMap<Candle[], Released>();

export function prepareStudies(history: Candle[] | undefined, viewKey: string, timeframe: string,
  market: Market, exchange: string, smc: Settings, squeeze: Settings) {
  const key = JSON.stringify([viewKey, timeframe, market, exchange, smc, squeeze]);
  const prior = history && released.get(history);
  // The incremental calculators still consume the current reconciled rows.
  // They validate the prefix and recompute on corrections or finalization.
  const studies = prior?.key === key ? prior.studies : createStudies(timeframe, market, exchange, smc, squeeze);
  return {
    ...studies,
    release() {
      if (history?.length) released = new WeakMap([[history, { key, studies }]]);
    },
  };
}
