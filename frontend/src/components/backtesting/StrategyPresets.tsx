import { useState } from 'react';
import type { BacktestInterval, BacktestParameters } from '../../types/api';
import { record, validConfig } from '../../services/strategyParameters';
import { Button } from '../common/Button';
import { Input } from '../common/Field';

const KEY = 'tradely.backtest.presets';

type Scope = { strategy: string; revision: string; interval: BacktestInterval; variant: string };
type Preset = Partial<Scope> & {
  name: string; config: BacktestParameters; created_at?: string; modified_at?: string;
};

function isPreset(value: unknown): value is Preset {
  return record(value) && typeof value.name === 'string' && value.name.trim().length > 0
    && value.name.length <= 100 && validConfig(value.config);
}

function readPresets(): Preset[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(value) ? value.filter(isPreset) : [];
  } catch {
    return [];
  }
}

export function StrategyPresets({ scope, config, onLoad, reset, validate }: {
  scope: Scope; config: BacktestParameters; onLoad: (value: BacktestParameters) => void; reset: () => void; validate: (value: BacktestParameters) => boolean;
}) {
  const [presets, setPresets] = useState(readPresets);
  const [name, setName] = useState('');
  const [source, setSource] = useState<Preset>();
  const [error, setError] = useState('');
  const scoped = (item: Preset) => (!item.interval || item.interval === scope.interval)
    && (!item.variant || item.variant === scope.variant) && (!item.strategy || item.strategy === scope.strategy);
  const compatible = (item: Preset) => scoped(item) && (!item.revision || item.revision === scope.revision);
  function persist(next: Preset[]) {
    setPresets(next);
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
      setError('');
    } catch {
      setError('Browser storage is unavailable. Preset changes apply to this session.');
    }
  }
  function save() {
    const label = name.trim();
    if (!label || !isPreset({ name: label, config }) || !validate(config)) {
      setError('Enter a preset name and correct any invalid strategy parameters.');
      return;
    }
    const now = new Date().toISOString();
    persist([...presets.filter(item => item !== source && !(scoped(item) && item.name === label)),
      { ...scope, name: label, config, created_at: source?.created_at ?? now, modified_at: now }]);
    setSource(undefined);
    setName('');
  }
  async function importFile(file: File | undefined) {
    if (!file) return;
    try {
      if (file.size > 64 * 1024) throw new Error('Preset file exceeds 64 KB.');
      const value: unknown = JSON.parse(await file.text());
      if (!record(value) || value.version !== 1 || !isPreset(value.preset)) throw new Error('Invalid Tradely preset file.');
      const item = value.preset;
      if (!validate(item.config) || !item.interval || !item.strategy || !item.variant || !item.revision || !compatible(item)) {
        throw new Error('The preset requires its recorded strategy revision, timeframe and variant.');
      }
      persist([...presets.filter(saved => !(scoped(saved) && saved.name === item.name)), item]);
      onLoad(item.config);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Unable to import preset.');
    }
  }
  function exportPreset(item: Preset) {
    const url = URL.createObjectURL(new Blob([JSON.stringify({ version: 1, preset: { ...scope, ...item } }, null, 2)],
      { type: 'application/json' }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'tradely-strategy-preset.json';
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }
  return <div className="space-y-2">
    <div className="flex flex-wrap items-end gap-2 rounded-md border border-terminal-borderSoft bg-terminal-panel p-2">
      <Button type="button" onClick={reset}>Reset Variant</Button>
      <Input label="Preset Name" wrapperClassName="w-48" value={name} maxLength={100}
        onChange={event => setName(event.target.value)} />
      <Button type="button" onClick={save}>{source ? 'Save rename' : 'Save Preset'}</Button>
      <label className="cursor-pointer rounded border border-terminal-border px-2 py-1 text-xs">
        Import Preset
        <input type="file" accept=".json,application/json" className="sr-only" onChange={event => {
          void importFile(event.target.files?.[0]);
          event.target.value = '';
        }} />
      </label>
    </div>
    {error && <p className="text-xs text-terminal-amber" role="alert">{error}</p>}
    {presets.filter(scoped).map(item => <div key={JSON.stringify([item.strategy, item.interval, item.variant, item.name])}
      className="flex flex-wrap items-center gap-2 rounded-md border border-terminal-borderSoft bg-terminal-panel px-2 py-1 text-xs">
      <span className="min-w-24 flex-1 truncate">{item.name} · {item.revision ?? 'Legacy'}</span>
      <Button type="button" variant="ghost" onClick={() => {
        if (compatible(item)) onLoad(item.config);
        else setError('This preset requires strategy revision ' + item.revision + '.');
      }}>Load</Button>
      <Button type="button" variant="ghost" disabled={!compatible(item)} onClick={() => {
        setSource(item); setName(item.name); onLoad(item.config);
      }}>Rename</Button>
      <Button type="button" variant="ghost" disabled={!compatible(item)} onClick={() => {
        setSource(undefined); setName(`${item.name} copy`); onLoad(item.config);
      }}>Duplicate</Button>
      <Button type="button" variant="ghost" onClick={() => exportPreset(item)}>Export</Button>
      <Button type="button" variant="ghost" onClick={() => {
        if (source === item) setSource(undefined);
        persist(presets.filter(value => value !== item));
      }}>Delete</Button>
    </div>)}
  </div>;
}
