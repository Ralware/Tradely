import { useId, useState } from 'react';
import { SettingControl } from '../analysis/IndicatorSettings';
import { Button } from '../common/Button';
import { Dialog } from '../common/Dialog';
import { Input } from '../common/Field';
import { InstrumentSearch } from '../instruments/InstrumentSearch';
import type { Field, ResearchIndicatorId, Settings } from '../../indicators/preferences';
import { originalSmcFields, parseSettings, researchFields, researchKinds } from '../../indicators/researchSettings';
import { lazyBearColors } from '../../indicators/researchRegistry';
import {
  catalogIds, defaultEntry, indicatorCatalog, isResearchId, isStudyId, type CatalogId, type StudyId,
} from '../../indicators/indicatorCatalog';
import type { useIndicatorCatalog } from '../../hooks/useIndicatorCatalog';
import type { useResearchIndicators } from '../../hooks/useResearchIndicators';
import './indicatorCatalog.css';

type Catalog = ReturnType<typeof useIndicatorCatalog>;

export function ResearchIndicatorSettings({ model, catalog, onClose }: {
  model: ReturnType<typeof useResearchIndicators>; catalog: Catalog; onClose: () => void;
}) {
  const [kind, setKind] = useState<CatalogId>(researchKinds[0]);
  const [query, setQuery] = useState('');
  const [presetView, setPresetView] = useState(false);
  const { status, values, canSave, temporary, save, applyForSession, retry } = model;
  const loading = status.phase === 'loading';
  const busy = status.phase === 'saving';
  const unavailable = status.phase === 'incompatible' || status.phase === 'request-failed';
  const activeKinds = catalogIds.filter(id => {
    if (id === 'superview_smc_v1') return values[id].enabled || values[id].stEnabled;
    if (id === 'superview_squeeze_v1') return values[id].enabled;
    return catalog.entries[id].enabled;
  });
  const active = activeKinds.includes(kind);
  const definition = indicatorCatalog[kind];
  const entry = catalog.entries[kind];
  const customized = isResearchId(kind) ? researchFields[kind].some(field => field.key !== 'enabled'
    && field.key !== 'stEnabled' && values[kind][field.key] !== field.default)
    : definition.fields.some(field => entry.values[field.key] !== field.default);
  const filter = query.trim().toLowerCase();
  const matches = catalogIds.filter(id => {
    const entry = indicatorCatalog[id];
    const text = [entry.name, entry.group, 'search' in entry ? entry.search : ''].join(' ').toLowerCase();
    return filter.split(/\s+/).every(word => text.includes(word));
  });
  const groups = [...new Set(matches.map(id => indicatorCatalog[id].group))];

  async function toggleResearch(id: ResearchIndicatorId, enable: boolean, reset = false) {
    const draft = { ...(reset ? defaultResearchValues(id) : values[id]), enabled: enable };
    if (id === 'superview_smc_v1') Object.assign(draft, { stEnabled: enable });
    if (canSave && !await save(id, draft)) return;
    if (!canSave) applyForSession(id, draft);
    if (reset || enable) catalog.setVisible(id, true);
  }

  return <Dialog title="Indicators" className="research-settings indicator-catalog" onClose={onClose} busy={busy}>
    {loading && <p role="status">Loading settings…</p>}
    {unavailable && <div role="alert" className="research-settings-notice">
      <p>Saved settings unavailable. {status.reason} Changes can be applied for this session.</p>
      <Button type="button" onClick={retry}>Retry loading settings</Button>
    </div>}
    {status.phase === 'save-failed' && <p role="alert">Settings were not saved. {status.reason}</p>}
    {catalog.storageError && <p role="alert">Browser storage is unavailable. Catalog changes apply for this session.</p>}
    <div className="indicator-catalog-tools">
      <Input aria-label="Search indicators" placeholder="Search indicators" type="search" value={query}
        onChange={event => { setQuery(event.target.value); setPresetView(false); }} />
      <Button type="button" aria-pressed={presetView} disabled={busy} onClick={() => setPresetView(!presetView)}>Presets</Button>
    </div>
    {presetView ? <Presets model={model} catalog={catalog} /> : <div className="indicator-panes">
      <div className="indicator-items" aria-label="Indicator catalog">
        {groups.map(group => <div key={group} role="group" aria-label={group}>
          <p>{group}</p>
          {matches.filter(id => indicatorCatalog[id].group === group).map(id => <button key={id} type="button"
            aria-pressed={id === kind} disabled={busy} onClick={() => setKind(id)}>
            {indicatorCatalog[id].name}
            {activeKinds.includes(id) && <span aria-hidden="true" data-hidden={!catalog.entries[id].visible} />}
          </button>)}
        </div>)}
        {!matches.length && <p role="status">No matching indicators.</p>}
      </div>
      <div className="indicator-details">
        <div className="indicator-actions">
          <h3>{definition.name}</h3>
          <Button type="button" disabled={busy || (loading && isResearchId(kind))}
            onClick={() => isResearchId(kind) ? void toggleResearch(kind, !active) : catalog.setEnabled(kind, !active)}>
            {active ? 'Disable' : 'Enable'}</Button>
          <Button type="button" disabled={busy || !active} onClick={() => catalog.setVisible(kind, !catalog.entries[kind].visible)}>
            {catalog.entries[kind].visible ? 'Hide' : 'Show'}</Button>
          <Button type="button" disabled={busy || (!active && !customized && entry.visible) || (loading && isResearchId(kind))}
            onClick={() => isResearchId(kind) ? void toggleResearch(kind, false, true) : catalog.remove(kind)}>Remove</Button>
        </div>
        {isResearchId(kind) && <>
          {temporary[kind] && <p role="status">This chart is using session-only settings.</p>}
          {!loading && <SettingsForm key={kind + String(values[kind].enabled) + String(values[kind].stEnabled)}
            fields={researchFields[kind]} kind={kind} values={values[kind]} original={originalSmcFields}
            busy={busy} save={save} canSave={canSave} applyForSession={applyForSession} onClose={onClose} />}
          <p className="mt-2 text-2xs text-terminal-muted">
            {kind === 'superview_smc_v1' ? <>SMC © LuxAlgo · <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/" target="_blank" rel="noreferrer">CC BY-NC-SA 4.0</a></>
              : <>Squeeze Momentum by <a href="https://www.tradingview.com/script/nqQ1DT5a-Squeeze-Momentum-Indicator-LazyBear/" target="_blank" rel="noreferrer">LazyBear</a></>}
          </p>
        </>}
        {isStudyId(kind) && <StudySettings key={kind + JSON.stringify(catalog.entries[kind].values)} kind={kind} catalog={catalog} onClose={onClose} />}
        {definition.group === 'Chart plugins' && <p>Open Chart studies to configure this overlay.</p>}
      </div>
    </div>}
  </Dialog>;
}

function defaultResearchValues(kind: ResearchIndicatorId) {
  return Object.fromEntries(researchFields[kind].map(field => [field.key, field.default]));
}

function StudySettings({ kind, catalog, onClose }: { kind: StudyId; catalog: Catalog; onClose: () => void }) {
  const entry = catalog.entries[kind];
  const definition = indicatorCatalog[kind];
  const [draft, setDraft] = useState(entry.values);
  const [comparison, setComparison] = useState(catalog.comparison);
  const [error, setError] = useState<string>();
  const comparisonId = useId();
  return <form className="research-settings-form" onSubmit={event => {
    event.preventDefault();
    try {
      if (catalog.saveStudy(kind, draft, definition.group === 'Comparison' ? comparison : catalog.comparison)) onClose();
    }
    catch (caught) { setError(caught instanceof Error ? caught.message : 'Check your settings.'); }
  }}>
    {definition.group === 'Comparison' && <div className="indicator-comparison">
      <label htmlFor={comparisonId}>Comparison symbol</label>
      <InstrumentSearch inputId={comparisonId} ariaLabel="Comparison symbol" value={comparison?.symbol ?? ''} placeholder="Find a comparison symbol"
        onSelect={instrument => setComparison({ id: instrument.instrument_id, symbol: instrument.symbol,
          currency: instrument.price_currency ?? instrument.currency })} />
      {comparison && <Button type="button" onClick={() => setComparison(undefined)}>Clear symbol</Button>}
    </div>}
    <fieldset className="research-settings-fields">
      <legend>Settings</legend>
      {definition.fields.map(field => <SettingControl key={field.key} field={field} value={draft[field.key]}
        onChange={value => setDraft(current => ({ ...current, [field.key]: value }))} />)}
      {kind === 'vwap' && <p>Intraday only. Resets at the start of each exchange session.</p>}
      {kind === 'percentage' && <p>Measures the return since the first candle in the loaded series.</p>}
    </fieldset>
    {error && <p role="alert">{error}</p>}
    <div className="research-settings-actions">
      <Button type="button" onClick={() => { setDraft(defaultEntry(kind).values); setError(undefined); }}>Restore defaults</Button>
      <Button type="button" onClick={onClose}>Cancel</Button>
      <Button type="submit" variant="primary">Apply</Button>
    </div>
  </form>;
}

function Presets({ model, catalog }: { model: ReturnType<typeof useResearchIndicators>; catalog: Catalog }) {
  const [name, setName] = useState('');
  const [error, setError] = useState<string>();
  const [selected, setSelected] = useState<string>();
  const loading = model.status.phase === 'loading';
  return <div className="indicator-presets">
    <form onSubmit={event => {
      event.preventDefault();
      try { catalog.savePreset(name, model.values); setName(''); setError(undefined); }
      catch (caught) { setError(caught instanceof Error ? caught.message : 'Preset could not be saved.'); }
    }}>
      <Input label="Preset name" maxLength={50} value={name} onChange={event => setName(event.target.value)} />
      <Button type="submit" disabled={loading || !name.trim()}>Save preset</Button>
    </form>
    {error && <p role="alert">{error}</p>}
    {selected && <p role="status">{selected} applied. SMC and Squeeze settings apply for this session. Open either package and choose Apply to save its settings.</p>}
    {!catalog.presets.length ? <p>No saved presets.</p> : <ul aria-label="Saved indicator presets">
      {catalog.presets.map(preset => <li key={preset.name}>
        <span>{preset.name}</span>
        <Button type="button" disabled={loading} onClick={() => {
          model.applyPresetForSession(preset.research);
          catalog.restorePreset(preset);
          setSelected(preset.name);
        }}>Apply<span className="sr-only"> {preset.name}</span></Button>
        <Button type="button" onClick={() => {
          catalog.removePreset(preset.name);
          if (preset.name === selected) setSelected(undefined);
        }}>Delete<span className="sr-only"> {preset.name}</span></Button>
      </li>)}
    </ul>}
  </div>;
}

function SettingsForm({ fields, kind, values, original, busy, save, canSave, applyForSession, onClose }: {
  fields: Field[]; kind: ResearchIndicatorId; values: Settings; original: Field[]; busy: boolean;
  canSave: boolean; applyForSession: (kind: ResearchIndicatorId, draft: Settings) => void;
  save: (kind: ResearchIndicatorId, draft: Settings) => Promise<boolean>; onClose: () => void;
}) {
  const [draft, setDraft] = useState(values);
  const [draftError, setDraftError] = useState<string>();
  const groups = Array.from(new Set(fields.map(field => field.group)));
  const [section, setSection] = useState(groups[0]);
  const isSqueeze = kind === 'superview_squeeze_v1';
  function reset(pine: boolean) {
    const next: Settings = Object.fromEntries(fields.map(field => [field.key, field.default]));
    if (pine && isSqueeze) Object.assign(next, lazyBearColors, { compatibility: 'Original script' });
    if (pine && !isSqueeze) Object.assign(next, Object.fromEntries(original.map(field => [field.key, field.default])),
      { stBull: '#008000ff', stBear: '#ff0000ff', premium: '#f2364533', equilibrium: '#878b9433', discount: '#08998133' });
    setDraft(next);
  }

  return <form className="research-settings-form" onSubmit={async event => {
    event.preventDefault();
    setDraftError(undefined);
    try {
      const validated = parseSettings(kind, draft);
      if (!canSave) {
        applyForSession(kind, validated);
        onClose();
      } else if (await save(kind, validated)) onClose();
    } catch (error) {
      setDraftError(error instanceof Error ? error.message : 'Check your settings.');
    }
  }}>
    <div className="research-settings-body">
      <div className="research-settings-sections" aria-label="Settings section">
        {groups.map(group => <button type="button" key={group} aria-pressed={section === group}
          onClick={() => setSection(group)}>{group}</button>)}
      </div>
      <fieldset disabled={busy} className="research-settings-fields">
        <legend>{section}</legend>
        {fields.filter(field => field.group === section).map(field => <SettingControl key={field.key} field={field}
          value={draft[field.key]} onChange={value => setDraft(previous => ({ ...previous, [field.key]: value }))} />)}
        {section === 'Compatibility' && <p>Corrected uses the BB multiplier. Original script uses the KC multiplier in both bands.</p>}
        {section === 'SuperTrend Inputs' && <p>Higher timeframes use chart observations. Turning off confirmation shows a provisional band.</p>}
        {section === 'Fair Value Gaps' && <p>Higher-timeframe gaps appear only after the source period is confirmed.</p>}
      </fieldset>
    </div>
    {draftError && <p role="alert">{draftError}</p>}
    <div className="research-settings-actions">
      <Button type="button" onClick={() => reset(true)} disabled={busy}>Original Pine defaults</Button>
      <Button type="button" onClick={() => reset(false)} disabled={busy}>Reset to Tradely Research</Button>
      {isSqueeze && <Button type="button" onClick={() => setDraft(previous => ({ ...previous, ...lazyBearColors }))} disabled={busy}>LazyBear colors</Button>}
      <Button type="button" onClick={onClose} disabled={busy}>Cancel</Button>
      <Button type="submit" variant="primary" loading={busy}>{canSave ? "Apply" : "Apply for this session"}</Button>
    </div>
  </form>;
}
