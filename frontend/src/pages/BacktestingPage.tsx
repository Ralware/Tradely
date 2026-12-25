import { StrategyPresets } from '../components/backtesting/StrategyPresets';
import { BacktestResults } from '../components/backtesting/BacktestResults';
import { BacktestDisclosure } from '../components/backtesting/BacktestDisclosure';
import { ExecutionFields } from '../components/backtesting/ExecutionFields';
import { ExperimentLibrary } from '../components/backtesting/ExperimentLibrary';
import { HistoryFields, todayUtc, useHistoryPreflight } from '../components/backtesting/HistoryFields';
import { JobTrackingActions } from '../components/backtesting/JobTrackingActions';
import { useBacktestJob } from '../hooks/useBacktestJob';
import { readVenueRules } from '../services/venueRules';
import { TREND_FALLBACK, parameterErrors, record, validConfig } from '../services/strategyParameters';
import { lazy, useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { InstrumentSearch } from '../components/instruments/InstrumentSearch';
import { backtestService } from '../services/backtestService';
import { backtestResultStatus } from '../services/backtestStatus';
import type { BacktestDataQualityPolicy, BacktestInterval, BacktestRegistry, BacktestRequest, BacktestResult, DirectionMode, Instrument, BacktestParameters, VenueRules } from '../types/api';
import { Button } from '../components/common/Button';
import { Card } from '../components/common/Card';
import { Input, Select } from '../components/common/Field';
import { Icon } from '../components/common/Icon';
import { PageHeader } from '../components/common/PageHeader';
import { ErrorState, Notice } from '../components/common/States';
import '../styles/workspaces.css';

const ResearchStudy = lazy(() => import('../components/backtesting/ResearchStudy').then(module => ({ default: module.ResearchStudy })));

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
  const [endMode, setEndMode] = useState<'latest' | 'fixed'>(() =>
    saved.endMode === 'fixed' || (saved.endMode === undefined && Boolean(saved.startDate && saved.endDate)) ? 'fixed' : 'latest');
  const [endDate, setEndDate] = useState(() => restored('endDate', todayUtc()));
  const [venueDraft, setVenueDraft] = useState<{ identity: string; rules?: VenueRules; error?: string }>();
  const [drafts, setDrafts] = useState<Record<string, BacktestParameters>>(() => {
    try {
      const stored: unknown = JSON.parse(localStorage.getItem('tradely.backtest.drafts') ?? '{}');
      return record(stored) ? Object.fromEntries(Object.entries(stored).filter(
        (entry): entry is [string, BacktestParameters] => validConfig(entry[1]))) : {};
    } catch {
      return {};
    }
  });
  const draftKey = `${strategyId}/${interval}/${variant}`;
  const strategy = registry?.strategies.find(item => item.id === strategyId)
    ?? (strategyId === TREND_FALLBACK.id ? TREND_FALLBACK : undefined);
  const variantDefault = registry?.variants[draftKey]?.parameters ?? Object.fromEntries(
    Object.entries(strategy?.parameters.properties ?? {}).map(([key, field]) => [key, field.default]));

  const strategyConfig = drafts[draftKey] ?? variantDefault;
  function setStrategyConfig(update: BacktestParameters | ((current: BacktestParameters) => BacktestParameters)) {
    const next = typeof update === 'function' ? update(strategyConfig) : update;
    const all = { ...drafts, [draftKey]: next };
    setDrafts(all);
    if (validConfig(next)) persist('drafts', all);
  }
  const [latestRun, setLatestRun] = useState<string>();
  const [comparisons, setComparisons] = useState<BacktestResult[]>([]);
  const [archived, setArchived] = useState(false);
  const [configurationOpen, setConfigurationOpen] = useState(true);
  const strategyErrors = parameterErrors(strategyConfig, strategy);

  const result = comparisons.at(-1) ?? null;
  const [loading, setLoading] = useState(false);
  const [storageWarning, setStorageWarning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const completed = useCallback((result: BacktestResult) => {
    setComparisons(items => [...items.filter(item => item.experiment_id !== result.experiment_id).slice(-1), result]);
    setLatestRun(result.experiment_id);
    setArchived(false);
  }, []);
  const job = useBacktestJob(completed);
  const active = loading || job.active;
  const end = endMode === 'latest' ? todayUtc() : endDate;
  const dateError = !end || end > todayUtc() || (startDate && (startDate > end
    || Date.parse(end) - Date.parse(startDate) > 3650 * 86_400_000))
    ? 'Choose an ordered historical period of up to 3650 days.' : undefined;
  const period = { evaluation_start: startDate || undefined, evaluation_end: endMode === 'fixed' ? endDate : undefined,
    history_mode: startDate ? 'configured' as const : 'available' as const };
  const assumptions = venueDraft?.identity === instrument?.instrument_id ? venueDraft : undefined;
  const rules = assumptions?.rules;
  const executionMode = rules ? 'venue' : 'normalized';
  const parsedCapital = Number(capital);
  const parsedRisk = Number(riskPercent) / 100;
  const parsedCost = Number(costBps);
  const parsedSlippage = Number(slippageBps);
  const parsedMaxPosition = Number(maxPositionPercent) / 100;
  const configIssues = [
    !instrument ? 'Select an instrument.' : undefined,
    !strategy || !strategy.intervals.includes(interval) ? 'Select a supported strategy and timeframe.' : undefined,
    strategy?.direction_modes && !strategy.direction_modes.includes(directionMode) ? 'Select a supported direction.' : undefined,
    variant !== 'A' && !registry?.variants[draftKey] ? 'Select an available research variant.' : undefined,
    strategy?.execution_modes && !strategy.execution_modes.includes(executionMode) ? 'Select a supported execution mode.' : undefined,
    assumptions?.error,
    ...Object.values(strategyErrors),
    !Number.isFinite(parsedCapital) || parsedCapital <= 0 ? 'Initial capital must be positive.' : undefined,
    !Number.isFinite(parsedRisk) || parsedRisk <= 0 || parsedRisk > 0.02 ? 'Risk per trade must be above 0 and at most 2%.' : undefined,
    !costBps.trim() || !Number.isFinite(parsedCost) || parsedCost < 0 ? 'Enter a nonnegative commission.' : undefined,
    !slippageBps.trim() || !Number.isFinite(parsedSlippage) || parsedSlippage < 0 || parsedCost + parsedSlippage > 500
      ? 'Enter nonnegative slippage. Combined costs can be at most 500 bps per side.' : undefined,
    !Number.isFinite(parsedMaxPosition) || parsedMaxPosition <= 0 || parsedMaxPosition > 1
      ? 'Maximum position must be above 0 and at most 100%.' : undefined,
  ].filter(Boolean);
  const preflightPayload: BacktestRequest | null = instrument && strategy && !dateError && !configIssues.length ? {
    instrument_id: instrument.instrument_id, interval, strategy_id: strategyId, execution_mode: executionMode,
    venue_rules: rules, initial_capital: parsedCapital, risk_fraction: parsedRisk, max_position_fraction: parsedMaxPosition,
    commission_bps_per_side: parsedCost, slippage_bps_per_side: parsedSlippage, cost_bps_per_side: parsedCost + parsedSlippage,
    variant, direction_mode: directionMode, data_quality_policy: dataQualityPolicy, strategy_config: strategyConfig, ...period,
  } : null;
  const { check: preflight, refresh: refreshPreflight, retry: retryPreflight } = useHistoryPreflight(preflightPayload);
  useEffect(() => {
    if (latestRun) refreshPreflight();
  }, [latestRun, refreshPreflight]);

  useEffect(() => {
    const controller = new AbortController();
    void backtestService.registry(controller.signal).then(setRegistry).catch((caught: unknown) => {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : 'Strategy registry unavailable.');
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(FORM_KEY, JSON.stringify({
        instrument, interval, strategyId, variant, directionMode, dataQualityPolicy, capital, riskPercent,
        maxPositionPercent, costBps, slippageBps, startDate, endMode, endDate,
      }));
    } catch {
      queueMicrotask(() => setStorageWarning('Browser storage is unavailable. This configuration applies to the current session.'));
    }
  }, [instrument, interval, strategyId, variant, directionMode, dataQualityPolicy,
    capital, riskPercent, maxPositionPercent, costBps, slippageBps, startDate, endMode, endDate]);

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
    if (!preflightPayload || !preflight?.data?.runnable) return;
    await job.start(preflightPayload);
  }

  async function reopen(id: string) {
    if (pending.current || job.active) return;
    const controller = new AbortController();
    pending.current = controller;
    setError(null);
    job.clearError();
    setLoading(true);
    try {
      const completed = await backtestService.reopen(id, controller.signal);
      if (controller.signal.aborted) return;
      setComparisons(items => [...items.filter(item => item.experiment_id !== completed.experiment_id).slice(-1), completed]);
      setArchived(true);
    } catch (caught) {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : 'Unable to reopen experiment.');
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
        actions={<Button type="button" variant="ghost" aria-controls="backtest-configuration-fields" aria-expanded={configurationOpen}
          icon={configurationOpen ? 'chevronUp' : 'chevronDown'} onClick={() => setConfigurationOpen((current) => !current)}>
          {configurationOpen ? 'Hide configuration' : 'Show configuration'}
        </Button>}
      >
        <form onSubmit={runBacktest} className="space-y-3" onChange={event => {
          if (!instrument || !(event.target instanceof HTMLInputElement) || !event.target.name) return;
          const identity = instrument.instrument_id;
          try {
            setVenueDraft({ identity, rules: readVenueRules(new FormData(event.currentTarget), identity) });
          } catch (failure) {
            setVenueDraft({ identity, error: failure instanceof Error ? failure.message : 'Check the venue assumptions.' });
          }
        }} onInvalid={(event) => {
          event.preventDefault();
          if (event.target instanceof HTMLInputElement) {
            setConfigurationOpen(true);
            setError(event.target.validationMessage);
          }
        }}>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" variant="primary" icon="flask" loading={active && !job.trackingPaused}
              disabled={active || !preflightPayload || !preflight?.data?.runnable}>
              Run Backtest
            </Button>
            {job.canCancel && <Button type="button" onClick={() => void job.cancel()}>Cancel Backtest</Button>}
            <JobTrackingActions job={job} />
            {!active && preflight?.error && <Button type="button" onClick={retryPreflight}>Retry history check</Button>}
            <span className="min-h-4 text-2xs text-terminal-muted" role="status">
              {job.label ?? (loading ? 'Opening saved result…' : job.cancelled ? 'Backtest cancelled' :
                preflight?.error ? 'History check failed.' : preflightPayload && !preflight ? 'Checking history…' : null)}
            </span>
          </div>
          {!active && configIssues[0] && <p className="text-xs text-terminal-amber">{configIssues[0]}</p>}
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
                onQueryEdit={() => { setInstrument(null); setVenueDraft(undefined); }}
                onSelect={item => { setInstrument(item); setVenueDraft(undefined); }}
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
              setVenueDraft(undefined);
              if (next && !next.intervals.includes(interval)) setInterval(next.intervals[0]);
              if (next?.direction_modes?.length && !next.direction_modes.includes(directionMode)) {
                setDirectionMode(next.direction_modes[0]);
              }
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
              ].filter(option => !strategy?.direction_modes || strategy.direction_modes.includes(option.value as DirectionMode))}
            />
            <div className="col-span-2 min-w-0 sm:col-span-1"><Select
              label="Historical Data Policy"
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
              <HistoryFields start={startDate} end={endDate} endMode={endMode} setEndMode={setEndMode} setStart={setStartDate} setEnd={setEndDate}
                preflight={preflight?.data} error={dateError ?? preflight?.error} />
            </div>
            {instrument?.market === 'crypto' && (!strategy?.execution_modes || strategy.execution_modes.includes('venue')) && <ExecutionFields key={instrument.instrument_id + strategyId} />}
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
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {Object.entries(strategy?.parameters.properties ?? {}).map(([key, field]) => {
                  const value = strategyConfig[key] ?? field.default;
                  if (Object.entries(strategy?.conditional_fields ?? {}).some(([toggle, fields]) =>
                    fields.includes(key) && strategyConfig[toggle] === false)) return null;
                  const label = field.title ?? key;
                  const change = (next: number | string | boolean) =>
                    setStrategyConfig(current => ({ ...current, [key]: next }));
                  if (field.type === 'boolean') return <label key={key} className="flex items-center gap-2 text-xs text-terminal-muted">
                    <input type="checkbox" checked={value === true} onChange={event => change(event.target.checked)} />
                    {label}
                  </label>;
                  if (field.enum) return <Select key={key} label={label} value={String(value ?? '')}
                    options={field.enum.map(option => ({ label: option, value: option }))}
                    onChange={event => change(event.target.value)} />;
                  const numeric = field.type === 'integer' || field.type === 'number';
                  return <Input key={key} label={label} type={numeric ? 'number' : 'text'}
                    min={field.minimum} max={field.maximum} step={field.type === 'integer' ? 1 : 'any'}
                    value={typeof value === 'string' || (typeof value === 'number' && Number.isFinite(value)) ? value : ''}
                    hint={field.description} error={strategyErrors[key]} onChange={event =>
                      change(numeric ? (event.target.value === '' ? NaN : Number(event.target.value)) : event.target.value)} />;
                })}
              </div>

              <StrategyPresets key={draftKey} scope={{ strategy: strategyId, revision: strategy?.version ?? '', interval, variant }}
                config={strategyConfig} validate={value => Object.keys(parameterErrors(value, strategy)).length === 0} onLoad={setStrategyConfig} reset={() => setStrategyConfig(variantDefault)} />
            </div>
          </details>
          </fieldset>
          </div>
        </form>

        <ExperimentLibrary active={active} revision={latestRun} registry={registry} reopen={reopen} removed={id => {
          setComparisons(items => items.filter(item => item.experiment_id !== id));
          if (result?.experiment_id === id) setArchived(true);
        }} />
        {(error || job.error) && <ErrorState className="mt-2" message={error ?? job.error!.message} />}
      </Card>

      {result?.calendar_estimated && <Notice tone="warning">The exchange calendar includes estimated sessions.</Notice>}
      {result?.market !== 'crypto' && result?.adjustment_mode && <Notice tone="warning">
        Historical prices use the {result.adjustment_mode.replaceAll('_', ' ')} basis.
        {result.adjustment_mode === 'split_adjusted' && ' Cash dividends are excluded.'}
      </Notice>}
      {storageWarning && <Notice tone="warning">{storageWarning}</Notice>}
      {result && (
        <BacktestResults key={result.experiment_id} result={result} comparisons={comparisons}
          {...backtestResultStatus(result, preflight?.data, {
            archived, running: job.active, cancelled: job.cancelled, failed: Boolean(job.error),
            validDraft: Boolean(preflightPayload),
          })} />
      )}
      <BacktestDisclosure label="Research studies">
        <ResearchStudy draft={preflightPayload} strategy={strategy} experiments={comparisons.flatMap(item =>
          item.experiment_id && item.dataset_id && item.data_quality_policy === 'strict_verified'
            ? [{ id: item.experiment_id, label: [item.symbol, item.interval?.toUpperCase(),
              item.effective_start?.slice(0, 10), item.experiment_id.slice(0, 8)].filter(Boolean).join(' · ') }]
            : [])} />
      </BacktestDisclosure>

    </div>
  );
}
