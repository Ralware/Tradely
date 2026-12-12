import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { analyticsViewStore } from '../../services/analyticsViewStore';
import { cn } from '../../utils/format';
import { getPreferences, savePreferences, type Field, type IndicatorId, type Preferences, type Settings } from '../../indicators/preferences';
import { Dialog } from '../common/Dialog';
import { Button } from '../common/Button';
import { ColorSwatch } from '../common/ColorSwatch';
import { Icon } from '../common/Icon';
import { Select } from '../common/Select';

const names = { smc: 'Smart Money Concepts', mlma: 'Machine Learning Moving Average' };
const pill = 'rounded border text-2xs font-medium transition-colors';

export function useIndicatorPreferences() {
  const [data, setData] = useState<Preferences | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      const response = await getPreferences(controller.signal);
      if (!response.stored.includes('legacy')) {
        const previous = analyticsViewStore.get();
        response.values.legacy = await savePreferences('legacy', {
          ...previous.overlays, rsi: previous.showRsi, macd: previous.showMacd,
        }, true);
      }
      if (!controller.signal.aborted) setData(response);
    }
    void load().catch((reason: Error) => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, [revision]);

  async function save(kind: IndicatorId, changes: Settings) {
    setBusy(true);
    setError(null);
    try {
      const values = await savePreferences(kind, changes);
      setData(value => value && ({ ...value, values: { ...value.values, [kind]: values } }));
      return true;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Settings could not be saved');
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { data, error, busy, save, retry: () => { setError(null); setRevision(value => value + 1); } };
}

export function IndicatorPill({ kind, active, disabled, onToggle, onSettings }: {
  kind: 'smc' | 'mlma'; active: boolean; disabled?: boolean; onToggle: () => void; onSettings: () => void;
}) {
  return <span className={cn('inline-flex items-stretch', pill, active
    ? 'border-terminal-accent/60 bg-terminal-accentSoft text-terminal-accent'
    : 'border-terminal-border text-terminal-muted hover:text-terminal-text')}>
    <button type="button" className="rounded-l px-1.5 py-0.5 hover:bg-terminal-hover" aria-pressed={active} disabled={disabled}
      data-tooltip={names[kind]} onClick={onToggle}>{kind.toUpperCase()}</button>
    <button type="button" className="inline-flex items-center justify-center rounded-r px-1 hover:bg-terminal-hover"
      aria-label={names[kind] + ' settings'} aria-haspopup="dialog"
      data-tooltip={names[kind] + ' settings'} disabled={disabled} onClick={onSettings}>
      <Icon name="settings" size={11} />
    </button>
  </span>;
}

export function SettingControl({ field, value, onChange }: { field: Field; value: Settings[string]; onChange: (value: Settings[string]) => void }) {
  const inputClass = 'w-full rounded border border-terminal-border bg-terminal-panel px-2 py-1 text-xs';
  if (field.type === 'boolean') {
    return <label className="flex cursor-pointer items-center gap-2 text-xs">
      <span className="relative flex h-3.5 w-3.5 shrink-0 items-center justify-center">
        <input type="checkbox" checked={value === true}
          className="peer h-full w-full cursor-pointer appearance-none rounded-sm border border-terminal-borderStrong bg-terminal-input checked:border-terminal-accent checked:bg-terminal-accent"
          onChange={event => onChange(event.target.checked)} />
        <Icon name="check" size={10} className="pointer-events-none absolute invisible text-white peer-checked:visible" />
      </span>
      {field.label}
    </label>;
  }
  if (field.type === 'color') {
    const color = String(value);
    const rgb = color.slice(0, -2);
    const alpha = color.slice(-2);
    const transparency = Math.round(100 - parseInt(alpha, 16) / 255 * 100);
    return <fieldset className="min-w-0 space-y-1">
      <legend className="text-xs">{field.label}</legend>
      <div className="flex gap-2">
        <ColorSwatch label={field.label} value={rgb} onChange={next => onChange(next + (alpha || 'ff'))} />
        <input className={inputClass} aria-label={field.label} value={rgb} autoComplete="off" spellCheck={false}
          onChange={event => onChange(event.target.value.trim() + (alpha || 'ff'))} />
      </div>
      <label className="flex items-center justify-between gap-2 text-2xs text-terminal-muted">Transparency
        <input type="number" className="w-16 border border-terminal-border bg-terminal-panel px-1" min={0} max={100}
          aria-label={field.label + ' transparency'} value={Number.isNaN(transparency) ? '' : transparency}
          onChange={event => {
            const value = event.target.valueAsNumber;
            if (value >= 0 && value <= 100) onChange(rgb + Math.round((100 - value) * 255 / 100).toString(16).padStart(2, '0'));
          }} />
      </label>
    </fieldset>;
  }
  if (field.type === 'select') {
    return <Select label={field.label} value={String(value)}
      className={cn(inputClass, 'min-h-0')}
      options={(field.options ?? []).map(option => ({ value: option, label: option }))}
      onChange={event => onChange(event.target.value)} />;
  }
  return <label className="flex min-w-0 flex-col gap-1 text-xs">{field.label}
    <input className={inputClass} type="number" value={typeof value === 'number' ? value : ''}
      min={field.min} max={field.max} step={field.step} required onChange={event => onChange(event.target.value === '' ? '' : event.target.valueAsNumber)} />
  </label>;
}

export function IndicatorSettingsDialog({ open, kind, values, fields, busy, error, save, onClose }: {
  open: boolean; kind: 'smc' | 'mlma'; values: Settings; fields: Field[]; busy: boolean; error: string | null;
  save: (kind: IndicatorId, changes: Settings) => Promise<boolean>; onClose: () => void;
}) {
  const [draft, setDraft] = useState(values);
  const groups = [...new Set(fields.map(field => field.group))];
  const [tab, setTab] = useState(groups[0]);
  const previouslyOpen = useRef(open);
  useLayoutEffect(() => {
    if (open && !previouslyOpen.current) {
      setDraft(values);
      setTab(fields[0]?.group);
    }
    previouslyOpen.current = open;
  }, [open, values, fields]);
  const visibleGroups = kind === 'mlma' ? [tab] : groups;
  return <Dialog open={open} title={names[kind] + ' Settings'} onClose={onClose} busy={busy} className="max-w-xl">
    <form className="space-y-3" noValidate onSubmit={async event => {
      event.preventDefault();
      const changes = Object.fromEntries(fields.filter(field => draft[field.key] !== values[field.key])
        .map(field => [field.key, draft[field.key]]));
      if (await save(kind, changes)) onClose();
    }}>
      {kind === 'mlma' && <div className="flex gap-2" aria-label="Settings section">
        {groups.map(group => <button key={group} type="button" aria-pressed={tab === group}
          className={cn(pill, 'px-2 py-1', tab === group && 'text-terminal-accent')} onClick={() => setTab(group)}>{group}</button>)}
      </div>}
      <div className="max-h-[60vh] space-y-4 overflow-y-auto pr-1">
        {visibleGroups.map(group => <fieldset key={group} className="space-y-2 border-t border-terminal-border pt-2">
          <legend className="pr-2 text-xs font-semibold">{group}</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            {fields.filter(field => field.group === group).map(field => <SettingControl key={field.key} field={field}
              value={draft[field.key]} onChange={value => setDraft(previous => ({ ...previous, [field.key]: value }))} />)}
          </div>
        </fieldset>)}
      </div>
      {error && <p role="alert" className="text-xs text-terminal-red">{error}</p>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" disabled={busy} onClick={() => setDraft(Object.fromEntries(fields.map(field => [field.key, field.default])))}>Reset to Defaults</Button>
        <Button type="button" disabled={busy} onClick={onClose}>Cancel</Button>
        <Button type="submit" variant="primary" loading={busy}>Apply</Button>
      </div>
    </form>
    <p className="mt-2 text-2xs text-terminal-muted">© LuxAlgo · Pine v5 adaptation · CC BY-NC-SA 4.0</p>
  </Dialog>;
}
