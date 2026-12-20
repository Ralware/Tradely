import { ExecutionFields } from '../components/backtesting/ExecutionFields';
import { readVenueRules } from '../services/venueRules';
import { DEFAULT_STRATEGY, STRATEGY_FIELDS, record, validConfig } from '../services/strategyParameters';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { InstrumentSearch } from '../components/instruments/InstrumentSearch';
import { backtestService } from '../services/backtestService';
import type { BacktestDataQualityPolicy, BacktestInterval, BacktestRequest, BacktestResult, DirectionMode, Instrument, StrategyConfig } from '../types/api';
import { formatNumber, formatPercent } from '../utils/format';
import { Button } from '../components/common/Button';
import { Card } from '../components/common/Card';
import { Input, Select } from '../components/common/Field';
import { Icon } from '../components/common/Icon';
import { PageHeader } from '../components/common/PageHeader';
import { EmptyState, ErrorState, Notice } from '../components/common/States';
import { Stat } from '../components/common/Stat';
import { TimeSeriesChart } from '../components/charts/TimeSeriesChart';
import type { TimeSeriesPoint } from '../components/charts/TimeSeriesChart';
import { TradesTable } from '../components/tables/TradesTable';
import tokens from '../styles/tokens.json';
import '../styles/workspaces.css';

const COMPARISON_METRICS: Array<{ label: string; value: (item: BacktestResult) => string }> = [
  { label: 'Net return', value: (item) => formatPercent(item.net_return_pct, 2, true) },
  { label: 'Trades', value: (item) => String(item.trade_count) },
  { label: 'Win rate', value: (item) => formatPercent(item.win_rate_pct) },
  {
    label: 'Profit factor',
    value: (item) => (item.profit_factor === 'infinite' ? '∞' : formatNumber(item.profit_factor, 2)),
  },
  { label: 'Max drawdown', value: (item) => formatPercent(item.max_drawdown_pct) },
];
const BACKTEST_INTERVALS: Array<{ value: BacktestInterval; label: string }> = [
  { value: '1h', label: '1H' },
  { value: '2h', label: '2H' },
  { value: '4h', label: '4H' },
  { value: '1d', label: '1D' },
  { value: '1wk', label: '1W' },
];

function readArray(key: string): unknown[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem('tradely.backtest.' + key) ?? '[]');
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

type Preset = { name: string; config: StrategyConfig; interval?: BacktestInterval };
function isPreset(value: unknown): value is Preset {
  return record(value) && typeof value.name === 'string' && validConfig(value.config);
}

export function BacktestingPage() {
  const [instrument, setInstrument] = useState<Pick<Instrument, 'instrument_id' | 'symbol' | 'market' | 'exchange'> | null>({
    instrument_id: 'crypto:BINANCE:BTCUSDT', symbol: 'BTCUSDT', market: 'crypto', exchange: 'BINANCE',
  });
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  const [interval, setInterval] = useState<BacktestInterval>('1d');
  const [directionMode, setDirectionMode] = useState<DirectionMode>('long_only');
  const [dataQualityPolicy, setDataQualityPolicy] = useState<BacktestDataQualityPolicy>('strict_verified');
  const [capital, setCapital] = useState('1000');
  const [riskPercent, setRiskPercent] = useState('0.5');
  const [costBps, setCostBps] = useState('0');
  const [slippageBps, setSlippageBps] = useState('0');
  const [maxPositionPercent, setMaxPositionPercent] = useState('95');
  const [drafts, setDrafts] = useState<Partial<Record<BacktestInterval, StrategyConfig>>>({});
  const strategyConfig = drafts[interval] ?? DEFAULT_STRATEGY;
  function setStrategyConfig(update: StrategyConfig | ((current: StrategyConfig) => StrategyConfig)) {
    setDrafts(current => ({ ...current, [interval]: typeof update === 'function'
      ? update(current[interval] ?? DEFAULT_STRATEGY) : update }));
  }
  const [savedPresets, setSavedPresets] = useState<Preset[]>(() => {
    return readArray('presets').filter(isPreset);
  });
  const [recent, setRecent] = useState(() => readArray('experiments').filter(
    (item): item is { id: string; label: string } => record(item) && typeof item.label === 'string'
      && typeof item.id === 'string' && /^[a-f0-9]{64}$/.test(item.id)));
  const [presetName, setPresetName] = useState('');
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

    if (pending.current) return;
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
    if (!Number.isFinite(parsedCost) || parsedCost < 0) {
      setError('Commission Must Be Zero or Positive');
      return;
    }
    if (!Number.isFinite(parsedSlippage) || parsedSlippage < 0 || parsedCost + parsedSlippage > 500) {
      setError('Commission plus Slippage Must Be at Most 500 bps per Side');
      return;
    }
    if (!Number.isFinite(parsedMaxPosition) || parsedMaxPosition <= 0 || parsedMaxPosition > 1) {
      setError('Max Position Must Be Above 0 and at Most 100%');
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

    await loadExperiment(
      `${instrument.symbol} · ${interval.toUpperCase()}`,
      'Backtest failed',
      signal => backtestService.run(payload, signal),
      completed => {
        if (!completed.experiment_id) return;
        const saved = [{ id: completed.experiment_id,
          label: [completed.symbol, interval.toUpperCase(), completed.executed_at, completed.experiment_id.slice(0, 8)].join(' ') },
          ...recent].slice(0, 30);
        setRecent(saved);
        persist('experiments', saved);
      },
    );
  }

  async function reproduce(id: string) {
    if (pending.current) return;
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
  }

  function reopen(id: string) {
    return loadExperiment('saved experiment', 'Unable to reopen experiment', signal => backtestService.reopen(id, signal));
  }

  async function loadExperiment(
    label: string,
    fallback: string,
    load: (signal: AbortSignal) => Promise<BacktestResult>,
    remember?: (completed: BacktestResult) => void,
  ) {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setError(null);
    setLoading(true);
    setRunningLabel(label);
    try {
      const completed = await load(controller.signal);
      if (controller.signal.aborted) return;
      setReproduction('');
      remember?.(completed);
      setComparisons(items => [...items.slice(-1), completed]);
    } catch (caught) {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : fallback);
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  const equityPoints: TimeSeriesPoint[] = useMemo(
    () =>
      (result?.equity_curve ?? []).map((point) => ({
        timestamp: point.timestamp,
        value: point.equity,
      })),
    [result],
  );

  // Visualisation only: the underwater curve is derived from equity points the
  // backend already returned. The headline figure is backend max_drawdown_pct.
  const drawdownPoints: TimeSeriesPoint[] = useMemo(() => {
    if (!result) {
      return [];
    }
    let peak = Number.NEGATIVE_INFINITY;
    return result.equity_curve.map((point) => {
      peak = Math.max(peak, point.equity);
      const drawdown = peak > 0 ? ((point.equity - peak) / peak) * 100 : 0;
      return { timestamp: point.timestamp, value: drawdown };
    });
  }, [result]);

  const profitFactor =
    result === null
      ? '—'
      : result.profit_factor === 'infinite'
        ? '∞'
        : formatNumber(result.profit_factor, 2);

  const conditionsDiffer =
    comparisons.length === 2 &&
    (comparisons[0].symbol !== comparisons[1].symbol ||
      comparisons[0].market !== comparisons[1].market ||
      comparisons[0].instrument?.instrument_id !== comparisons[1].instrument?.instrument_id ||
      comparisons[0].date_range?.start !== comparisons[1].date_range?.start ||
      comparisons[0].date_range?.end !== comparisons[1].date_range?.end ||
      comparisons[0].source !== comparisons[1].source ||
      comparisons[0].interval !== comparisons[1].interval ||
      comparisons[0].fingerprint !== comparisons[1].fingerprint ||
      comparisons[0].availability_digest !== comparisons[1].availability_digest ||
      comparisons[0].adjustment_mode !== comparisons[1].adjustment_mode ||
      JSON.stringify(comparisons[0].venue_rules) !== JSON.stringify(comparisons[1].venue_rules) ||
      comparisons[0].data_adjusted !== comparisons[1].data_adjusted ||
      comparisons[0].data_quality_policy !== comparisons[1].data_quality_policy ||
      comparisons[0].direction_mode !== comparisons[1].direction_mode ||
      JSON.stringify(comparisons[0].execution_assumptions) !==
        JSON.stringify(comparisons[1].execution_assumptions));

  return (
    <div className="app-page workstation-page">
      <PageHeader title="Backtesting" subtitle="Trend breakout" />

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
          <div id="backtest-configuration-fields" className="backtest-disclosure-body" data-expanded={configurationOpen} inert={!configurationOpen}>
          <div className="space-y-3">
          <section className="workstation-subcard p-2.5 sm:p-3" aria-labelledby="backtest-assumptions-title">
            <h3 id="backtest-assumptions-title" className="mb-2 border-b border-terminal-border pb-1.5 text-2xs font-semibold uppercase tracking-wider text-terminal-muted">
              Instrument, Timeframe &amp; Execution Assumptions
            </h3>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            <div className="min-w-0">
              <label htmlFor="backtest-instrument" className="mb-1 block text-2xs font-medium text-terminal-muted">Instrument</label>
              <InstrumentSearch
                inputId="backtest-instrument"
                value={instrument?.symbol}
                onQueryEdit={() => setInstrument(null)}
                onSelect={setInstrument}
                inputClassName="h-8"
              />
            </div>
            <Select
              label="Backtest Timeframe"
              value={interval}
              onChange={(event) => setInterval(event.target.value as BacktestInterval)}
              options={BACKTEST_INTERVALS}
            />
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
            <Select
              label="Historical Data Policy"
              hint="Exploratory runs may use unverified corporate-action history."
              value={dataQualityPolicy}
              onChange={(event) => setDataQualityPolicy(event.target.value as BacktestDataQualityPolicy)}
              options={[
                { value: 'strict_verified', label: 'Strict · verified data' },
                { value: 'exploratory_unverified', label: 'Exploratory · unverified' },
              ]}
            />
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
            {instrument?.market === 'crypto' && <ExecutionFields key={instrument.instrument_id} />}
          </section>
          <details className="backtest-disclosure workstation-subcard group">
            <summary className="flex cursor-pointer items-center justify-between gap-2 px-2.5 py-2 text-xs font-semibold text-terminal-text hover:bg-terminal-hover">
              <span>
                Strategy Configuration{' '}
                {JSON.stringify(strategyConfig) !== JSON.stringify(DEFAULT_STRATEGY) ? (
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
                      {STRATEGY_FIELDS.slice(ranges[0], ranges[1]).map((field) => (
                        <Input
                          key={field.key}
                          label={field.label}
                          type="number"
                          min={field.min}
                          max={field.max}
                          step={field.step}
                          value={strategyConfig[field.key]}
                          hint={field.hint}
                          error={strategyErrors[field.key]}
                          onChange={(event) =>
                            setStrategyConfig((current) => ({
                              ...current,
                              [field.key]: event.target.value === '' ? 0 : Number(event.target.value),
                            }))
                          }
                        />
                      ))}
                    </div>
                  </details>
                );
              })}

              <div className="flex flex-wrap items-end gap-2 rounded-md border border-terminal-borderSoft bg-terminal-panel p-2">
                <Button type="button" variant="secondary" className="h-9" onClick={() => setStrategyConfig(DEFAULT_STRATEGY)}>
                  Reset to Defaults
                </Button>
                <Input
                  label="Preset Name"
                  wrapperClassName="w-48"
                  value={presetName}
                  onChange={(event) => setPresetName(event.target.value)}
                  placeholder="My configuration"
                />
                <Button
                  type="button"
                  variant="secondary"
                  className="h-9"
                  onClick={() => {
                    if (!presetName.trim()) {
                      setError('Enter a name for this configuration');
                      return;
                    }
                    const next = [
                      ...savedPresets.filter((preset) => preset.interval !== interval || preset.name !== presetName.trim()),
                      { name: presetName.trim(), interval, config: strategyConfig },
                    ];
                    setSavedPresets(next);
                    persist('presets', next);
                    setPresetName('');
                  }}
                >
                  Save Preset
                </Button>
              </div>

              {savedPresets.length > 0 ? (
                <div className="space-y-1">
                  {savedPresets.filter(preset => !preset.interval || preset.interval === interval).map((preset) => (
                    <div
                      key={JSON.stringify([preset.interval, preset.name])}
                      className="flex flex-wrap items-center gap-2 rounded-md border border-terminal-borderSoft bg-terminal-panel px-2 py-1 text-2xs"
                    >
                      <span className="min-w-24 flex-1 truncate text-terminal-text">{preset.name} · {preset.interval?.toUpperCase() ?? 'Legacy'}</span>
                      <Button type="button" variant="ghost" onClick={() => setStrategyConfig(preset.config)}>
                        Load
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        onClick={() => {
                          setPresetName(`${preset.name} copy`);
                          setStrategyConfig(preset.config);
                        }}
                      >
                        Duplicate
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        onClick={() => {
                          const next = savedPresets.filter((item) => item !== preset);
                          setSavedPresets(next);
                          persist('presets', next);
                        }}
                      >
                        Delete
                      </Button>
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          </details>
          </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-terminal-border pt-3">
            <Button type="submit" variant="primary" icon="flask" loading={loading} disabled={!instrument}>
              Run Backtest
            </Button>
            <span className="min-h-4 text-2xs text-terminal-muted" role="status">{loading ? `Running ${runningLabel}…` : null}</span>
          </div>
        </form>

        {recent.length > 0 && <details className="mt-2 text-xs text-terminal-muted">
          <summary>Recent experiments</summary>
          {recent.map(item => <button key={item.id} type="button" disabled={loading}
            className="block py-1 text-left hover:text-terminal-text" onClick={() => void reopen(item.id)}>
            {item.label}
          </button>)}
        </details>}
        {error ? <ErrorState className="mt-2" message={error} /> : null}
      </Card>

      {result?.calendar_estimated && <Notice tone="warning">NSE session times use an estimated BSE calendar.</Notice>}
      {result?.market !== 'crypto' && result?.adjustment_mode && <Notice tone="warning">
        Historical prices use the {result.adjustment_mode.replaceAll('_', ' ')} basis.
        {result.adjustment_mode === 'split_adjusted' && ' Cash dividends are excluded.'}
      </Notice>}
      {storageWarning && <Notice tone="warning">{storageWarning}</Notice>}
      {loading && !result ? (
        <Card>
          <EmptyState title="Running Backtest" description="Fetching history and replaying the strategy." icon="flask" />
        </Card>
      ) : result ? (
        <div className="space-y-3">
          {result.experiment_id && result.dataset_id && <div className="flex items-center gap-3 text-xs">
            <button type="button" className="underline" disabled={loading}
              onClick={() => void reproduce(result.experiment_id!)}>Reproduce from saved data</button>
            <span role="status">{reproduction}</span>
          </div>}
          {result.validation?.issues.length ? <details className="text-xs">
            <summary>Coverage issues · {result.validation.issues.join(', ')}</summary>
            {result.validation.missing_ranges.map(([start, end]) =>
              <div key={start}>{start} – {end}</div>)}
          </details> : null}
          {result.data_quality_warning ? <Notice tone="warning">{result.data_quality_warning}</Notice> : null}
          <Card title={loading ? 'Previous backtest result' : 'Backtest result'}
            subtitle={`${result.symbol} · ${result.interval?.toUpperCase() ?? 'Interval unavailable'} · ${result.source} · ${result.cost_bps_per_side ? "Modeled costs" : "Zero costs"}`}>
            <div className="workstation-metrics">
              <div className="workstation-metric-group workstation-metric-group--highlighted">
                <Stat
                  surface={false}
                  label="Net Return"
                  value={formatPercent(result.net_return_pct, 2, true)}
                  tone={result.net_return_pct > 0 ? 'positive' : result.net_return_pct < 0 ? 'negative' : 'neutral'}
                  hint={`Final Equity ${formatNumber(result.final_equity, 2)}`}
                />
                <Stat surface={false} label="Net P/L" value={formatNumber(result.net_profit_loss, 2)} tone={result.net_profit_loss >= 0 ? 'positive' : 'negative'} hint="After modeled execution costs" />
              </div>
              <div className="workstation-metric-group workstation-metric-group--three">
                <Stat surface={false} label="Max Drawdown" value={formatPercent(result.max_drawdown_pct)} tone="negative" />
                <Stat surface={false} label="Trades" value={String(result.trade_count)} hint={`Win Rate ${formatPercent(result.win_rate_pct)}`} />
                <Stat surface={false} label="Net Profit Factor" value={profitFactor} />
              </div>
            </div>
          </Card>

          <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
            <Card
              className="xl:col-span-7"
              title="Equity Curve"
              subtitle={`${result.strategy} · ${
                result.direction_mode === 'short_only'
                  ? 'Short Only'
                  : result.direction_mode === 'long_short'
                    ? 'Long + Short'
                    : 'Long Only'
              } · ${result.strategy_version}`}
            >
              <TimeSeriesChart
                points={equityPoints}
                height={240}
                color={tokens.colors.marketBlue}
                baseline={result.initial_capital}
                valueFormatter={(value) => formatNumber(value, 2)}
                ariaLabel="Backtest Equity Curve"
              />
            </Card>
            <Card className="xl:col-span-5" title="Drawdown" subtitle="From the equity curve">
              <TimeSeriesChart
                points={drawdownPoints}
                height={240}
                color={tokens.colors.red}
                baseline={0}
                valueFormatter={(value) => `${formatNumber(value, 2)}%`}
                ariaLabel="Backtest Drawdown Curve"
              />
            </Card>
          </div>

          <details className="backtest-disclosure group panel-surface">
          <summary className="flex cursor-pointer items-center justify-between px-3 py-2.5 text-xs font-semibold hover:bg-terminal-hover">
            Performance and execution metrics
            <Icon name="chevronDown" size={13} className="text-terminal-muted transition-transform group-open:rotate-180" />
          </summary>
          <div className="grid gap-2 border-t border-terminal-border p-2.5 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Gross P/L" value={formatNumber(result.gross_pnl, 2)} />
            <Stat label="Maker Fees" value={formatNumber(result.total_maker_fees, 2)} hint="No passive orders in this strategy" />
            <Stat label="Taker Fees" value={formatNumber(result.total_taker_fees, 2)} />
            <Stat label="Total Fees" value={formatNumber(result.total_fees, 2)} />
            <Stat label="Average Winner" value={formatNumber(result.average_winning_trade, 2)} hint="Net of costs" />
            <Stat label="Average Loser" value={formatNumber(result.average_losing_trade, 2)} hint="Net of costs" />
            <Stat
              label="Expectancy per Trade"
              value={formatNumber(result.expectancy_per_trade, 2)}
              hint="Net of Costs"
            />
            <Stat label="Buy and hold" value={formatPercent(result.buy_hold_return_pct)} hint="Same tradable period and costs" />
            <Stat label="Excess return" value={formatPercent(result.excess_return_pct)} hint="Percentage points over buy and hold" />
            <Stat label="CAGR" value={formatPercent(result.cagr_pct)} hint="At least one year of measured equity" />
            <Stat label="Calmar ratio" value={formatNumber(result.calmar_ratio, 2)} hint="Annual growth / maximum drawdown" />
            <Stat label="Turnover" value={formatNumber(result.two_way_turnover_over_starting_capital, 2)} hint="Traded notional / initial capital" />
            <Stat label="Execution costs" value={formatPercent(result.trading_cost_pct_initial_capital)} hint="Fees and slippage / initial capital" />
            <Stat label="Candles loaded" value={formatNumber(result.history_bars, 0)} hint={result.interval} />
            <Stat label="Tradable history" value={result.effective_bars == null ? '—' : `${result.effective_bars} bars`} hint={result.effective_start?.slice(0, 10)} />
            <Stat label="Sharpe (Annualised)" value={formatNumber(result.sharpe_daily_annualized, 2)} hint={`${result.risk_return_observations ?? '—'} ${result.risk_return_frequency ?? 'daily'} returns`} />
            <Stat label="Sortino (Annualised)" value={formatNumber(result.sortino_daily_annualized, 2)} hint={`${result.risk_return_observations ?? '—'} ${result.risk_return_frequency ?? 'daily'} returns`} />
            <Stat
              label="Costs per Side"
              value={`${formatNumber(result.cost_bps_per_side, 2)} bps`}
              hint={result.data_adjusted === true ? 'Adjusted Data' : result.data_adjusted === false ? 'Unadjusted Data' : 'Adjustment status unknown'}
            />
          </div>
          </details>

          <Card title="Trades" subtitle={`${result.symbol} · ${result.trade_count} Round Trips`}>
            <p className="mb-2 text-xs text-terminal-muted">
              {result.venue_rules ? 'Venue assumptions from ' + result.venue_rules.source : 'Normalized research with theoretical quantities'}
            </p>
            {!!result.rejected_entries?.length && <details className="mb-2 text-xs text-terminal-muted">
              <summary>Rejected entries ({result.rejected_entries.length})</summary>
              <ul className="max-h-40 overflow-auto">
                {result.rejected_entries.map(item => <li key={item.timestamp}>{item.timestamp} · {item.reason}</li>)}
              </ul>
            </details>}
            <TradesTable trades={result.trades} />
          </Card>

          <Card
            title="Strategy Configuration Used"
            subtitle={`${result.strategy_version}${result.executed_at ? ` · ${result.executed_at}` : ''}`}
          >
            <div className="grid gap-1 text-2xs sm:grid-cols-3 lg:grid-cols-5">
              {STRATEGY_FIELDS.map((field) => (
                <div
                  key={field.key}
                  className="flex items-baseline justify-between gap-2 rounded border border-terminal-borderSoft bg-terminal-panel px-2 py-1"
                >
                  <span className="truncate text-terminal-muted">{field.label}</span>
                  <strong className="shrink-0 font-semibold text-terminal-text">
                    {result.strategy_config[field.key]}
                  </strong>
                </div>
              ))}
            </div>
            <div className="mt-1.5 grid gap-1 text-2xs sm:grid-cols-2 lg:grid-cols-4">
              {Object.entries({
                'Fast SMA': 'sma_fast',
                'Slow SMA': 'sma_slow',
                RSI: 'rsi',
                ADX: 'adx',
                ATR: 'atr',
                'Donchian Entry Level': 'donchian_entry',
                'Donchian Exit Level': 'donchian_exit',
                'Relative Volume': 'relative_volume',
              }).map(([label, key]) => (
                <div
                  key={key}
                  className="workstation-subcard flex items-baseline justify-between gap-2 px-2 py-1"
                >
                  <span className="truncate text-terminal-muted">Latest {label}</span>
                  <strong className="num shrink-0 font-semibold text-terminal-text">
                    {formatNumber(result.strategy_indicators[key] ?? null, 2)}
                  </strong>
                </div>
              ))}
            </div>
          </Card>

          {comparisons.length > 1 ? (
            <Card
              title="Backtest Comparison"
              subtitle="Only equivalent symbol, date and execution conditions should be compared."
            >
              <div className="workstation-ledger-scroll" role="region" aria-label="Backtest comparison table" tabIndex={0}>
                <table className="workstation-table workstation-comparison-table text-left text-2xs">
                  <thead>
                    <tr>
                      <th scope="col">Metric / Parameter</th>
                      {comparisons.map((item, index) => (
                        <th
                          key={`${item.executed_at}-${index}`}
                          scope="col"
                          className="text-right"
                        >
                          Run {index + 1} · {item.symbol}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {COMPARISON_METRICS.map((metric) => (
                      <tr key={metric.label}>
                        <th scope="row" className="font-normal text-terminal-muted">{metric.label}</th>
                        {comparisons.map((item, index) => (
                          <td key={index} className="num text-right text-terminal-text">
                            {metric.value(item)}
                          </td>
                        ))}
                      </tr>
                    ))}
                    {STRATEGY_FIELDS.map((field) => (
                      <tr key={field.key}>
                        <th scope="row" className="font-normal text-terminal-muted">{field.label}</th>
                        {comparisons.map((item, index) => (
                          <td key={index} className="num text-right text-terminal-text">
                            {item.strategy_config[field.key]}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {conditionsDiffer ? (
                <p className="mt-2 text-2xs text-terminal-amber">
                  Test conditions differ; results are not directly equivalent.
                </p>
              ) : null}
            </Card>
          ) : null}

          {result.limitations.length > 0 ? (
            <Card title="Model Limitations">
              <ul className="list-disc space-y-0.5 pl-4 text-2xs leading-relaxed text-terminal-muted">
                {result.limitations.map((limitation) => (
                  <li key={limitation}>{limitation}</li>
                ))}
              </ul>
            </Card>
          ) : null}
        </div>
      ) : (
        <Card>
          <EmptyState title="No Backtest Run" description="Configure a symbol and run the simulation." icon="flask" />
        </Card>
      )}

      <Notice className="mt-3">Historical Simulation</Notice>
    </div>
  );
}
