import { useCallback, useState } from 'react';
import type { FormEvent } from 'react';
import { useResearchJob } from '../../hooks/useBacktestJob';
import { backtestService } from '../../services/backtestService';
import { record } from '../../services/strategyParameters';
import type { BacktestRequest, RegisteredDataset, StrategyDefinition, StudyResult } from '../../types/api';
import { formatNumber, formatPercent } from '../../utils/format';
import { Button } from '../common/Button';
import { DateField } from '../common/DateField';
import { Input, Select } from '../common/Field';
import { Notice } from '../common/States';
import { JobTrackingActions } from './JobTrackingActions';

const LAST_STUDY = 'tradely.backtest.lastStudy';

function readPlan() {
  try {
    const plan: unknown = JSON.parse(localStorage.getItem(LAST_STUDY) ?? 'null');
    return record(plan) ? plan : undefined;
  } catch {
    return undefined;
  }
}

export function ResearchStudy({ experiments, draft, strategy }: {
  experiments: { id: string; label: string }[];
  draft: BacktestRequest | null;
  strategy?: StrategyDefinition;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const [datasets, setDatasets] = useState(() => String(readPlan()?.datasets ?? ''));
  const [search, setSearch] = useState('explicit');
  const [definitions, setDefinitions] = useState('');
  const [trainEnd, setTrainEnd] = useState('');
  const [holdout, setHoldout] = useState('');
  const [criterion, setCriterion] = useState('sharpe_annualized');
  const [window, setWindow] = useState('expanding');
  const [filter, setFilter] = useState('all');
  const [error, setError] = useState('');
  const [result, setResult] = useState<StudyResult>();
  const [lastPlan, setLastPlan] = useState(readPlan);
  const job = useResearchJob('tradely.backtest.studyJob', backtestService.startStudy, setResult, 'study', open);
  const captured = useCallback((saved: RegisteredDataset) =>
    setDatasets(current => [...new Set([...current.split(/\s*,\s*/).filter(Boolean), saved.dataset_id])].join(', ')), []);
  const capture = useResearchJob<BacktestRequest, RegisteredDataset>(
    'tradely.backtest.datasetJob', backtestService.registerDataset, captured, 'dataset', open,
  );
  const registered = datasets.split(/\s*,\s*/).filter(Boolean);
  const entry = Object.entries(strategy?.search_space ?? {})[0];
  const defaults = search === 'explicit' ? (entry ? entry[1].slice(0, 2).map(value => ({ [entry[0]]: value })) : [{}])
    : (entry ? { [entry[0]]: entry[1] } : {});

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    if (!(selected.length + registered.length) || !trainEnd || !holdout || trainEnd >= holdout) {
      setError('Select saved datasets and place the training boundary before the final holdout.');
      return;
    }
    const data = new FormData(event.currentTarget);
    let parameters: unknown;
    try {
      parameters = definitions ? JSON.parse(definitions) : defaults;
    } catch {
      setError('Enter valid JSON for the candidate configurations or grid.');
      return;
    }
    const plan = {
      experiments: selected, datasets: registered, strategy_id: strategy?.id, train_end: trainEnd, holdout_start: holdout, criterion, search,
      reveal_holdout: !registered.length,
      seed: Number(data.get('seed') ?? 42), random_candidates: Number(data.get('samples') ?? 4),
      trial_budget: Number(data.get('budget')), step_days: Number(data.get('step')),
      minimum_trades: Number(data.get('min_trades')),
      training_days: window === 'rolling' ? Number(data.get('training_days')) : null,
      ...(search === 'explicit' ? { candidates: parameters } : { ranges: parameters }),
    };
    try {
      localStorage.setItem(LAST_STUDY, JSON.stringify(plan));
    } catch {
      setError('The plan can be resumed during this session. Browser storage is unavailable.');
    }
    setLastPlan(plan);
    await job.start(plan);
  }

  return <details id="backtest-research" className="backtest-disclosure group panel-surface mb-3"
    onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer px-3 py-2.5 text-xs font-semibold">Research studies</summary>
    <div className="space-y-3 border-t border-terminal-border p-3">
      <div className="space-y-2">
        <Button type="button" disabled={capture.active || !draft || draft.data_quality_policy !== 'strict_verified'}
          loading={capture.active && !capture.trackingPaused}
          onClick={() => { if (draft) void capture.start(draft); }}>Register selected history</Button>
        {capture.canCancel && <Button type="button" onClick={() => void capture.cancel()}>Cancel registration</Button>}
        <JobTrackingActions job={capture} />
        {capture.label && <p role="status" className="text-xs text-terminal-muted">{capture.label}</p>}
        {capture.error && <Notice tone="warning">{capture.error.message}</Notice>}
        <Input label="Registered dataset IDs" value={datasets} onChange={event => setDatasets(event.target.value)}
          hint="Separate dataset IDs with commas. Registered studies seal the holdout until you reveal it." />
      </div>
      <form className="space-y-3" onSubmit={event => void submit(event)}>
        <fieldset disabled={job.active} className="min-w-0 space-y-3">
          <div className="space-y-1 text-xs">
            <p className="font-semibold">Saved input datasets</p>
            {experiments.length === 0 && <p className="text-terminal-muted">Save a strict 1D, 4H, or 1H experiment to prepare a study.</p>}
            <div className="max-h-28 space-y-1 overflow-y-auto">
              {experiments.map(item => <label key={item.id} className="flex items-start gap-2">
                <input type="checkbox" checked={selected.includes(item.id)} onChange={event => {
                  setSelected(event.target.checked ? [...selected, item.id] : selected.filter(id => id !== item.id));
                }} disabled={selected.length >= 8 && !selected.includes(item.id)} />
                <span className="min-w-0 break-all">{item.label}</span>
              </label>)}
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            <DateField label="First training cutoff (UTC)" value={trainEnd} onChange={setTrainEnd} />
            <DateField label="Final holdout starts (UTC)" value={holdout} onChange={setHoldout} />
            <Input name="step" label="Validation window (days)" type="number" min={1} defaultValue={30} required />
            <Select label="Training window" value={window} onChange={event => setWindow(event.target.value)}
              options={[{ value: 'expanding', label: 'Expanding' }, { value: 'rolling', label: 'Rolling' }]} />
            {window === 'rolling' && <Input name="training_days" label="Rolling training days" type="number" min={1} defaultValue={365} required />}
            <Select label="Training selection criterion" value={criterion} onChange={event => setCriterion(event.target.value)}
              options={[{ value: 'sharpe_annualized', label: 'Sharpe ratio' }, { value: 'calmar_ratio', label: 'Calmar ratio' },
                { value: 'net_return_pct', label: 'Net return' }]} />
            <Input name="min_trades" label="Minimum training trades" type="number" min={0} max={1000} defaultValue={5} required />
            <Input name="budget" label="Total trial budget" type="number" min={1} max={256} defaultValue={32} required />
            <Select label="Search method" value={search} options={[
              { value: 'explicit', label: 'Explicit candidates' }, { value: 'grid', label: 'Grid' }, { value: 'random', label: 'Seeded random' },
            ]} onChange={event => {
              const next = event.target.value;
              if ((next === 'explicit') !== (search === 'explicit')) setDefinitions('');
              setSearch(next);
            }} />
            {search === 'random' && <>
              <Input name="seed" label="Random seed" type="number" min={0} defaultValue={42} required />
              <Input name="samples" label="Sampled candidates" type="number" min={1} max={64} defaultValue={2} required />
            </>}
          </div>
          <label className="block text-xs">
            {search === 'explicit' ? 'Candidate overrides (JSON array)' : 'Grid values by parameter (JSON object)'}
            <textarea className="control mt-1 min-h-16 w-full font-mono" value={definitions}
              placeholder={JSON.stringify(defaults)} onChange={event => setDefinitions(event.target.value)} />
          </label>
        </fieldset>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" variant="primary" loading={job.active && !job.trackingPaused}
            disabled={job.active || (!selected.length && !registered.length)}>Run study</Button>
          {lastPlan && <Button type="button" disabled={job.active} onClick={() => void job.start(lastPlan)}>Resume last plan</Button>}
          {lastPlan?.reveal_holdout === false && <Button type="button" disabled={job.active}
            onClick={() => void job.start({ ...lastPlan, reveal_holdout: true })}>Reveal final holdout</Button>}
          {job.canCancel && <Button type="button" onClick={() => void job.cancel()}>Cancel study</Button>}
          <JobTrackingActions job={job} />
          <span role="status" className="text-xs text-terminal-muted">
            {job.label ?? (job.cancelled ? 'Study cancelled. Completed trials are checkpointed.' : '')}
            {job.active && job.trialsProcessed != null && ` · ${job.trialsProcessed} trials processed`}
            {job.active && job.trialsPlanned != null && ` of up to ${job.trialsPlanned}`}
            {job.active && !!job.trialsFailed && ` · ${job.trialsFailed} failed`}
          </span>
        </div>
      </form>
      {(error || job.error) && <Notice tone="warning">{error || job.error?.message}</Notice>}
      {result && <>
        {result.study_status === 'no_valid_trials' && <Notice tone="warning">No valid out-of-sample trials completed.</Notice>}
        {result.study_status === 'partially_completed' && <Notice tone="warning">Some inputs or trials failed. Available results follow.</Notice>}
        <p className="text-xs text-terminal-muted">
          {result.trials.length} trial records · {result.reused_trials ?? 0} reused · {result.trial_budget} declared maximum
        </p>
        {Object.entries(result.holdout_visibility ?? {}).map(([id, status]) => <p key={id} className="text-xs text-terminal-muted">
          {id.slice(0, 10)} · {status.replaceAll('_', ' ')}
        </p>)}
        {result.failures.map(failure => <Notice tone="warning" key={failure.experiment_id}>{failure.message}</Notice>)}
        <Select label="Study result filter" value={filter} onChange={event => setFilter(event.target.value)}
          options={['all', 'train', 'validation', 'holdout', 'failed'].map(value => ({ value, label: value }))} />
        <div className="workstation-ledger-scroll" role="region" aria-label="Walk-forward trials" tabIndex={0}>
          <table className="workstation-table text-left text-xs">
            <thead><tr>
              <th>Instrument</th><th>Fold</th><th>Stage</th><th>Candidate</th><th>Trades</th><th>Net return</th><th>Drawdown</th><th>Sharpe</th><th>Return change vs train</th>
            </tr></thead>
            <tbody>{result.trials.filter(trial => filter === 'all' || filter === trial.stage || (filter === 'failed' && trial.error))
              .map(trial => <tr key={`${trial.study_id}/${trial.trial}`}>
                <td>{trial.instrument_id}</td><td>{trial.fold + 1}</td><td>{trial.stage}</td>
                <td><details><summary>{trial.variant}</summary><pre className="whitespace-pre-wrap">{JSON.stringify(trial.config, null, 2)}</pre></details></td>
                {trial.error ? <td colSpan={5}>{trial.error}</td> : <>
                  <td>{trial.metrics?.trade_count}</td><td>{formatPercent(trial.metrics?.net_return_pct)}</td>
                  <td>{formatPercent(trial.metrics?.max_drawdown_pct)}</td><td>{formatNumber(trial.metrics?.sharpe_annualized, 2)}</td>
                  <td>{trial.out_of_sample_change_pct_points === undefined ? '—' :
                    `${formatNumber(trial.out_of_sample_change_pct_points, 2)} pp`}</td>
                </>}
              </tr>)}</tbody>
          </table>
        </div>
      </>}
    </div>
  </details>;
}
