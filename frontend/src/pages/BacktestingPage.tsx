import { StrategyPresets } from '../components/backtesting/StrategyPresets';
import { BacktestResults } from '../components/backtesting/BacktestResults';
import { ExecutionFields } from '../components/backtesting/ExecutionFields';
import { ExperimentLibrary } from '../components/backtesting/ExperimentLibrary';
import { ResearchStudy } from '../components/backtesting/ResearchStudy';
import { HistoryFields, todayUtc, useHistoryPreflight } from '../components/backtesting/HistoryFields';
import { useBacktestJob } from '../hooks/useBacktestJob';
import { readVenueRules } from '../services/venueRules';
import { DEFAULT_STRATEGY, STRATEGY_FIELDS, record, validConfig } from '../services/strategyParameters';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { InstrumentSearch } from '../components/instruments/InstrumentSearch';
import { backtestService } from '../services/backtestService';
import type { BacktestDataQualityPolicy, BacktestInterval, BacktestRegistry, BacktestRequest, BacktestResult, DirectionMode, Instrument, StrategyConfig } from '../types/api';
import { Button } from '../components/common/Button';
import { Card } from '../components/common/Card';
import { Input, Select } from '../components/common/Field';
import { Icon } from '../components/common/Icon';
import { PageHeader } from '../components/common/PageHeader';
import { EmptyState, ErrorState, Notice } from '../components/common/States';
import '../styles/workspaces.css';

const BACKTEST_INTERVALS: Array<{ value: BacktestInterval; label: string }> = [
  { value: '1h', label: '1H' },
  { value: '2h', label: '2H' },
  { value: '4h', label: '4H' },
  { value: '1d', label: '1D' },
  { value: '1wk', label: '1W' },
];
type InstrumentTarget = Pick<Instrument, 'instrument_id' | 'symbol' | 'market' | 'exchange'>;
const DEFAULT_INSTRUMENT: InstrumentTarget = {
  instrument_id: 'crypto:BINANCE:BTCUSDT', symbol: 'BTCUSDT', market: 'crypto', exchange: 'BINANCE',
};
const FORM_KEY = 'tradely.backtest.configuration';

function readArray(key: string): unknown[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem('tradely.backtest.' + key) ?? '[]');
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

export function BacktestingPage() {
  const [saved] = useState<Record<string, unknown>>(() => {
    try {
      const value: unknown = JSON.parse(localStorage.getItem(FORM_KEY) ?? '{}');
      return record(value) ? value : {};
    } catch {
      return {};
    }
  });
  const restored = (field: string, fallback: string) => typeof saved[field] === 'string' ? saved[field] as string : fallback;
  const [instrument, setInstrument] = useState<InstrumentTarget | null>(() => {
    const value = saved.instrument;
    if (record(value) && typeof value.instrument_id === 'string' && typeof value.symbol === 'string'
        && typeof value.exchange === 'string' && (value.market === 'crypto' || value.market === 'india' || value.market === 'global')) {
      return { instrument_id: value.instrument_id, symbol: value.symbol, exchange: value.exchange, market: value.market };
    }
    return DEFAULT_INSTRUMENT;
  });
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  const [interval, setInterval] = useState<BacktestInterval>(() => BACKTEST_INTERVALS.find(
    item => item.value === saved.interval)?.value ?? '1d');
  const [directionMode, setDirectionMode] = useState<DirectionMode>(
    saved.directionMode === 'short_only' || saved.directionMode === 'long_short' ? saved.directionMode : 'long_only');
  const [dataQualityPolicy, setDataQualityPolicy] = useState<BacktestDataQualityPolicy>(
    saved.dataQualityPolicy === 'exploratory_unverified' ? saved.dataQualityPolicy : 'strict_verified');
  const [capital, setCapital] = useState(() => restored('capital', '1000'));
  const [riskPercent, setRiskPercent] = useState(() => restored('riskPercent', '0.5'));
  const [costBps, setCostBps] = useState(() => restored('costBps', '0'));
  const [slippageBps, setSlippageBps] = useState(() => restored('slippageBps', '0'));
  const [maxPositionPercent, setMaxPositionPercent] = useState(() => restored('maxPositionPercent', '95'));
  const [registry, setRegistry] = useState<BacktestRegistry>();
  const [strategyId, setStrategyId] = useState(() => restored('strategyId', 'trend-donchian'));
  const [variant, setVariant] = useState<'A' | 'B' | 'C'>(saved.variant === 'B' || saved.variant === 'C' ? saved.variant : 'A');
  const [startDate, setStartDate] = useState(() => restored('startDate', ''));
  const [endDate, setEndDate] = useState(() => restored('endDate', todayUtc()));
  const [drafts, setDrafts] = useState<Record<string, StrategyConfig>>(() => {
    try {
      const stored: unknown = JSON.parse(localStorage.getItem('tradely.backtest.drafts') ?? '{}');
      return record(stored) ? Object.fromEntries(Object.entries(stored).filter(
        (entry): entry is [string, StrategyConfig] => validConfig(entry[1]))) : {};
    } catch {
      return {};
    }
  });
  const draftKey = `${strategyId}/${interval}/${variant}`;
  const variantDefault = registry?.variants[draftKey]?.parameters ?? DEFAULT_STRATEGY;
  const strategyConfig = drafts[draftKey] ?? variantDefault;
  function setStrategyConfig(update: StrategyConfig | ((current: StrategyConfig) => StrategyConfig)) {
    const next = typeof update === 'function' ? update(strategyConfig) : update;
    const all = { ...drafts, [draftKey]: next };
    setDrafts(all);
    if (validConfig(next)) persist('drafts', all);
  }
  const [recent, setRecent] = useState(() => readArray('experiments').filter(
    (item): item is { id: string; label: string } => record(item) && typeof item.label === 'string'
      && typeof item.id === 'string' && /^[a-f0-9]{64}$/.test(item.id)));
  const [comparisons, setComparisons] = useState<BacktestResult[]>([]);
  const [configurationOpen, setConfigurationOpen] = useState(true);
  const strategyErrors = useMemo(() => {
    const errors: Partial<Record<keyof StrategyConfig, string>> = {};
    STRATEGY_FIELDS.forEach((field) => {
      const value = strategyConfig[field.key];
      if (!Number.isFinite(value) || value < field.min || value > field.max) errors[field.key] = `Enter a value from ${field.min} to ${field.max}.`;
      else if (field.step === 1 && !Number.isInteger(value)) errors[field.key] = 'Enter a whole number.';
    });
    if (strategyConfig.sma_fast_period >= strategyConfig.sma_slow_period) errors.sma_fast_period = 'Fast SMA must be less than slow SMA.';
    return errors;
  }, [strategyConfig]);

  const result = comparisons.at(-1) ?? null;
  const [reproduction, setReproduction] = useState('');
  const [loading, setLoading] = useState(false);
  const [runningLabel, setRunningLabel] = useState('');
  const [storageWarning, setStorageWarning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const completed = useCallback((result: BacktestResult) => {
    setReproduction('');
    setComparisons(items => [...items.slice(-1), result]);
    const identity = result.experiment_id;
    if (identity) setRecent(items => [{ id: identity,
      label: `${result.symbol} · ${result.interval?.toUpperCase()} · ${result.effective_start?.slice(0, 10)}` },
      ...items.filter(item => item.id !== identity)].slice(0, 30));
  }, []);
  const job = useBacktestJob(completed);
  const active = loading || job.active;
  const strategy = registry?.strategies.find(item => item.id === strategyId);
  const dateError = !endDate || endDate > todayUtc() || (startDate && startDate > endDate)
    ? 'Choose a historical start and end in chronological order.' : undefined;
  const period = { evaluation_start: startDate || undefined, evaluation_end: endDate,
    history_mode: startDate ? 'configured' as const : 'available' as const };
  const preflightPayload = instrument && !dateError && Object.keys(strategyErrors).length === 0 ? {
    instrument_id: instrument.instrument_id, interval, strategy_id: strategyId,
    variant, direction_mode: directionMode, data_quality_policy: dataQualityPolicy, strategy_config: strategyConfig, ...period,
  } : null;
  const preflight = useHistoryPreflight(preflightPayload);

  useEffect(() => {
    const controller = new AbortController();
    void backtestService.registry(controller.signal).then(setRegistry).catch((caught: unknown) => {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : 'Strategy registry unavailable.');
    });
    void backtestService.list(controller.signal).then(({ items }) => {
      setRecent(current => {
        const known = new Set(items.map(item => item.id));
        return [...items.map(item => ({ id: item.id, label: item.damaged ? `Damaged experiment ${item.id.slice(0, 8)}`
          : `${item.symbol ?? 'Experiment'} · ${item.interval?.toUpperCase() ?? ''} · ${item.effective_start?.slice(0, 10) ?? item.id.slice(0, 8)}` })),
        ...current.filter(item => !known.has(item.id))].slice(0, 30);
      });
    }).catch((caught: unknown) => {
      if (!controller.signal.aborted) setStorageWarning(caught instanceof Error ? caught.message : 'Archive list unavailable.');
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(FORM_KEY, JSON.stringify({
        instrument, interval, strategyId, variant, directionMode, dataQualityPolicy, capital, riskPercent,
        maxPositionPercent, costBps, slippageBps, startDate, endDate,
      }));
    } catch {
      queueMicrotask(() => setStorageWarning('Browser storage is unavailable. This configuration applies to the current session.'));
    }
  }, [instrument, interval, strategyId, variant, directionMode, dataQualityPolicy,
    capital, riskPercent, maxPositionPercent, costBps, slippageBps, startDate, endDate]);

  function persist(key: string, value: unknown) {
    try {
      localStorage.setItem('tradely.backtest.' + key, JSON.stringify(value));
    } catch {
      setStorageWarning('Browser storage is unavailable. Changes are available for this session.');
    }
  }

  async function runBacktest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    job.clearError();

    if (pending.current || job.active) return;
    const parsedCapital = Number(capital);
    const parsedRisk = Number(riskPercent) / 100;
    const parsedCost = Number(costBps);
    const parsedSlippage = Number(slippageBps);
    const parsedMaxPosition = Number(maxPositionPercent) / 100;

    if (!instrument) {
      setError('Select an instrument before running the backtest');
      return;
    }
    if (Object.keys(strategyErrors).length > 0) {
      setError(Object.values(strategyErrors)[0] ?? 'Correct the strategy settings before running.');
      return;
    }
    if (!Number.isFinite(parsedCapital) || parsedCapital <= 0) {
      setError('Initial Capital Must Be Positive');
      return;
    }
    if (!Number.isFinite(parsedRisk) || parsedRisk <= 0 || parsedRisk > 0.02) {
      setError('Risk per Trade Must Be Above 0 and at Most 2%');
      return;
    }
    if (!costBps.trim() || !Number.isFinite(parsedCost) || parsedCost < 0) {
      setError('Commission Must Be Zero or Positive');
      return;
    }
    if (!slippageBps.trim() || !Number.isFinite(parsedSlippage) || parsedSlippage < 0 || parsedCost + parsedSlippage > 500) {
      setError('Commission plus Slippage Must Be at Most 500 bps per Side');
      return;
    }
    if (!Number.isFinite(parsedMaxPosition) || parsedMaxPosition <= 0 || parsedMaxPosition > 1) {
      setError('Max Position Must Be Above 0 and at Most 100%');
      return;
    }

    if (dateError || preflight?.data?.runnable === false) {
      setError(dateError ?? 'Resolve the historical preflight issues before running.');
      return;
    }
    let rules;
    try {
      rules = readVenueRules(new FormData(event.currentTarget), instrument.instrument_id);
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Check the venue assumptions.');
      return;
    }
    const payload: BacktestRequest = {
      execution_mode: rules ? 'venue' : 'normalized',
      venue_rules: rules,
      instrument_id: instrument.instrument_id,
      interval,
      ...period,
      strategy_id: strategyId,
      variant,
      initial_capital: parsedCapital,
      risk_fraction: parsedRisk,
      cost_bps_per_side: parsedCost + parsedSlippage,
      commission_bps_per_side: parsedCost,
      slippage_bps_per_side: parsedSlippage,
      max_position_fraction: parsedMaxPosition,
      direction_mode: directionMode,
      data_quality_policy: dataQualityPolicy,
      strategy_config: strategyConfig,
    };

    await job.start(payload);
  }

  const reproduce = useCallback(async (id: string) => {
    if (pending.current || job.active) return;
    const controller = new AbortController();
    pending.current = controller;
    setError(null);
    setReproduction('');
    setRunningLabel('reproduction');
    setLoading(true);
    try {
      const check = await backtestService.reproduce(id, controller.signal);
      if (!controller.signal.aborted) {
        if (check.matches) setReproduction('All simulation fields match the saved result.');
        else setError('Reproduction differs in ' + check.differences.join(', '));
      }
    } catch (caught) {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : 'Unable to reproduce.');
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [job.active]);

  async function removeExperiment(identity: string) {
    await backtestService.remove(identity);
    setComparisons(items => items.filter(item => item.experiment_id !== identity));
    const remaining = recent.filter(item => item.id !== identity);
    setRecent(remaining);
    persist('experiments', remaining);
  }

  function reopen(id: string) {
    return loadExperiment('saved experiment', 'Unable to reopen experiment', signal => backtestService.reopen(id, signal));
  }

  async function loadExperiment(
    label: string,
    fallback: string,
    load: (signal: AbortSignal) => Promise<BacktestResult>,
  ) {
    if (pending.current || job.active) return;
    const controller = new AbortController();
    pending.current = controller;
    setError(null);
    job.clearError();
    setLoading(true);
    setRunningLabel(label);
    try {
      const completed = await load(controller.signal);
      if (controller.signal.aborted) return;
      setReproduction('');
      setComparisons(items => [...items.slice(-1), completed]);
    } catch (caught) {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : fallback);
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setLoading(false);
    }
  }


  return (
    <div className="app-page workstation-page">
      <PageHeader title="Backtesting" />

      <Card
        className="mb-3"
        title="Backtest Configuration"
        subtitle="Completed candles · Theoretical quantities by default"
        actions={<Button type="button" variant="ghost" aria-controls="backtest-configuration-fields" aria-expanded={configurationOpen}
          icon={configurationOpen ? 'chevronUp' : 'chevronDown'} onClick={() => setConfigurationOpen((current) => !current)}>
          {configurationOpen ? 'Hide configuration' : 'Show configuration'}
        </Button>}
      >
        <form onSubmit={runBacktest} className="space-y-3" onInvalid={(event) => {
          event.preventDefault();
          if (event.target instanceof HTMLInputElement) {
            setConfigurationOpen(true);
            setError(event.target.validationMessage);
          }
        }}>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" variant="primary" icon="flask" loading={active}
              disabled={!preflightPayload || !preflight?.data?.runnable}>
              Run Backtest
            </Button>
            {job.canCancel && <Button type="button" onClick={() => void job.cancel()}>Cancel Backtest</Button>}
            <span className="min-h-4 text-2xs text-terminal-muted" role="status">
              {job.label ?? (loading ? `Running ${runningLabel}…` : job.cancelled ? 'Backtest cancelled' :
                preflightPayload && !preflight ? 'Checking history…' : null)}
            </span>
            {result && <a href="#backtest-overview" className="text-xs underline">View selected result</a>}
          </div>
          <div id="backtest-configuration-fields" className="backtest-disclosure-body" data-expanded={configurationOpen} inert={!configurationOpen}>
          <fieldset disabled={active} className="min-w-0 space-y-3">
          <section className="workstation-subcard p-2.5 sm:p-3" aria-labelledby="backtest-assumptions-title">
            <h3 id="backtest-assumptions-title" className="mb-2 border-b border-terminal-border pb-1.5 text-2xs font-semibold uppercase tracking-wider text-terminal-muted">
              Instrument, Timeframe &amp; Execution Assumptions
            </h3>
            <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
            <div className="col-span-2 min-w-0 sm:col-span-1">
              <label htmlFor="backtest-instrument" className="mb-1 block text-2xs font-medium text-terminal-muted">Instrument</label>
              <InstrumentSearch
                inputId="backtest-instrument"
                value={instrument?.symbol}
                onQueryEdit={() => setInstrument(null)}
                onSelect={setInstrument}
                inputClassName="h-8"
              />
              {instrument && <p className="mt-1 break-all text-2xs text-terminal-muted">{instrument.instrument_id}</p>}
            </div>
            <Select label="Strategy" value={strategyId} options={registry?.strategies.map(item => ({
              value: item.id, label: item.name,
            })) ?? [{ value: strategyId, label: 'Trend + Donchian' }]} onChange={event => {
              setStrategyId(event.target.value);
              setVariant('A');
              const next = registry?.strategies.find(item => item.id === event.target.value);
              if (next && !next.intervals.includes(interval)) setInterval(next.intervals[0]);
            }} />
            <Select
              label="Backtest Timeframe"
              value={interval}
              onChange={event => {
                const next = event.target.value as BacktestInterval;
                setInterval(next);
                if (registry && !registry.variants[`${strategyId}/${next}/${variant}`]) setVariant('A');
              }}
              options={BACKTEST_INTERVALS.filter(item => !strategy || strategy.intervals.includes(item.value))}
            />
            <Select label="Research variant" value={variant} onChange={event => setVariant(event.target.value as typeof variant)}
              options={(registry?.variants[`${strategyId}/${interval}/A`] ? ['A', 'B', 'C'] : ['A'])
                .map(value => ({ value, label: `Variant ${value} · untested` }))} />
            <Select
              label="Strategy Direction"
              value={directionMode}
              onChange={(event) => setDirectionMode(event.target.value as DirectionMode)}
              options={[
                { value: 'long_only', label: 'Long Only' },
                { value: 'short_only', label: 'Short Only' },
                { value: 'long_short', label: 'Long + Short' },
              ]}
            />
            <div className="col-span-2 min-w-0 sm:col-span-1"><Select
              label="Historical Data Policy"
              hint="Exploratory runs may use unverified corporate-action history."
              value={dataQualityPolicy}
              onChange={(event) => setDataQualityPolicy(event.target.value as BacktestDataQualityPolicy)}
              options={[
                { value: 'strict_verified', label: 'Strict · verified data' },
                { value: 'exploratory_unverified', label: 'Exploratory · unverified' },
              ]}
            /></div>
            <Input
              label="Initial Capital"
              type="number"
              min={0}
              step="any"
              value={capital}
              onChange={(event) => setCapital(event.target.value)}
            />
            <Input
              label="Risk per Trade (%)"
              type="number"
              min={0}
              max={2}
              step="any"
              value={riskPercent}
              onChange={(event) => setRiskPercent(event.target.value)}
              hint="Maximum 2%"
            />
            <Input
              label="Taker Commission per Fill (bps)"
              type="number"
              min={0}
              step="any"
              value={costBps}
              onChange={(event) => setCostBps(event.target.value)}
            />
            <Input
              label="Slippage per Side (bps)"
              type="number"
              min={0}
              max={500}
              step="any"
              value={slippageBps}
              onChange={(event) => setSlippageBps(event.target.value)}
              hint="Added to commission in execution costs."
            />
            <Input
              label="Max Position (%)"
              type="number"
              min={0}
              max={100}
              step="any"
              value={maxPositionPercent}
              onChange={(event) => setMaxPositionPercent(event.target.value)}
            />
            </div>
            <div className="mt-3">
              <HistoryFields start={startDate} end={endDate} setStart={setStartDate} setEnd={setEndDate}
                preflight={preflight?.data} error={dateError ?? preflight?.error} />
            </div>
            {instrument?.market === 'crypto' && <ExecutionFields key={instrument.instrument_id} />}
          </section>
          <details className="backtest-disclosure workstation-subcard group">
            <summary className="flex cursor-pointer items-center justify-between gap-2 px-2.5 py-2 text-xs font-semibold text-terminal-text hover:bg-terminal-hover">
              <span>
                Strategy Configuration{' '}
                {JSON.stringify(strategyConfig) !== JSON.stringify(variantDefault) ? (
                  <span className="text-terminal-amber">· Modified</span>
                ) : (
                  <span className="text-terminal-muted">· Defaults</span>
                )}
              </span>
              <Icon
                name="chevronDown"
                size={13}
                className="shrink-0 text-terminal-muted transition-transform group-open:rotate-180"
              />
            </summary>
            <div className="space-y-2 border-t border-terminal-border p-2">
              <label className="flex items-center gap-2 text-xs text-terminal-muted">
                <input type="checkbox" checked={strategyConfig.use_volume_filter !== false}
                  onChange={event => setStrategyConfig({ ...strategyConfig, use_volume_filter: event.target.checked })} />
                Require relative volume confirmation
              </label>
              {(['Trend', 'Momentum', 'Volatility', 'Entry and Exit'] as const).map((section, sectionIndex) => {
                const ranges = [[0, 2], [2, 6], [6, 9], [9, 13]][sectionIndex];
                return (
                  <details key={section} open className="backtest-disclosure group/section rounded-md border border-terminal-border bg-terminal-panel p-2">
                    <summary className="flex cursor-pointer items-center justify-between gap-2 text-2xs font-semibold uppercase tracking-wide text-terminal-muted hover:text-terminal-text">
                      {section}
                      <Icon
                        name="chevronDown"
                        size={12}
                        className="shrink-0 transition-transform group-open/section:rotate-180"
                      />
                    </summary>
                    <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                      {STRATEGY_FIELDS.slice(ranges[0], ranges[1]).filter(field =>
                        !strategy || strategy.parameters.properties[field.key]).map((field) => (
                        <Input
                          key={field.key}
                          label={field.label}
                          type="number"
                          min={field.min}
                          max={field.max}
                          step={field.step}
                          value={Number.isFinite(strategyConfig[field.key]) ? strategyConfig[field.key] : ''}
                          hint={field.hint}
                          error={strategyErrors[field.key]}
                          onChange={(event) =>
                            setStrategyConfig((current) => ({
                              ...current,
                              [field.key]: event.target.value === '' ? NaN : Number(event.target.value),
                            }))
                          }
                        />
                      ))}
                    </div>
                  </details>
                );
              })}

              <StrategyPresets key={draftKey} scope={{ strategy: strategyId, revision: strategy?.version ?? '', interval, variant }}
                config={strategyConfig} onLoad={setStrategyConfig} reset={() => setStrategyConfig(variantDefault)} />
            </div>
          </details>
          </fieldset>
          </div>
        </form>

        <ExperimentLibrary active={active} revision={recent[0]?.id} registry={registry} reopen={reopen} />
        {(error || job.error) && <ErrorState className="mt-2" message={error ?? job.error!.message} />}
        {record(job.error?.detail) && <details className="mt-2 text-xs text-terminal-muted">
          <summary>Failure diagnostics</summary>
          <pre className="max-h-60 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(job.error.detail, null, 2)}</pre>
        </details>}
      </Card>

      <ResearchStudy experiments={recent} />
      {result?.calendar_estimated && <Notice tone="warning">The exchange calendar includes estimated sessions.</Notice>}
      {result?.market !== 'crypto' && result?.adjustment_mode && <Notice tone="warning">
        Historical prices use the {result.adjustment_mode.replaceAll('_', ' ')} basis.
        {result.adjustment_mode === 'split_adjusted' && ' Cash dividends are excluded.'}
      </Notice>}
      {storageWarning && <Notice tone="warning">{storageWarning}</Notice>}
      {active && !result ? (
        <Card>
          <EmptyState title="Running Backtest" description="Fetching history and replaying the strategy." icon="flask" />
        </Card>
      ) : result ? (
        <BacktestResults key={result.experiment_id} result={result} comparisons={comparisons} active={active}
          previous={Boolean(active || job.error || job.cancelled)} reproduction={reproduction}
          reproduce={reproduce} remove={removeExperiment} />
      ) : (
        <Card>
          <EmptyState title="No Backtest Run" description="Configure a symbol and run the simulation." icon="flask" />
        </Card>
      )}

    </div>
  );
}
