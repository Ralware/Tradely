import { useState } from 'react';
import { SettingControl } from '../analysis/IndicatorSettings';
import { Button } from '../common/Button';
import { Dialog } from '../common/Dialog';
import type { Field, ResearchIndicatorId, Settings } from '../../indicators/preferences';
import { lazyBearColors, researchIndicators } from '../../indicators/researchRegistry';
import type { useResearchIndicators } from '../../hooks/useResearchIndicators';

const kinds: ResearchIndicatorId[] = ['superview_smc_v1', 'superview_squeeze_v1'];
const enabled: Field = { key: 'enabled', label: 'Enabled', group: 'General', default: true, type: 'boolean' };

export function ResearchIndicatorSettings({ model, onClose }: {
  model: ReturnType<typeof useResearchIndicators>; onClose: () => void;
}) {
  const [kind, setKind] = useState<ResearchIndicatorId>(kinds[0]);
  const { data, error, busy, save, retry } = model;
  return <Dialog title="Indicators" className="research-settings" onClose={onClose} busy={busy}>
    <div className="symbol-categories" aria-label="Indicator packages">
      {kinds.map(item => <button key={item} type="button" aria-pressed={item === kind} disabled={busy}
        onClick={() => setKind(item)}>{researchIndicators[item].name}</button>)}
    </div>
    {data?.fields[kind] && data.values[kind]
      ? <SettingsForm key={kind} fields={[enabled, ...data.fields[kind].map(field => field.group === 'Smart Money Concepts'
        ? { ...field, group: 'General' } : field)]} kind={kind} values={data.values[kind]} original={data.fields.smc}
        busy={busy} save={save} onClose={onClose} />
      : <p role="status">{error ? <button type="button" onClick={retry}>Retry loading settings</button> : 'Loading settings…'}</p>}
    {error && <p role="alert" className="text-terminal-red">{error}</p>}
    <p className="mt-2 text-2xs text-terminal-muted">
      {kind === 'superview_smc_v1' ? <>SMC © LuxAlgo · <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/" target="_blank" rel="noreferrer">CC BY-NC-SA 4.0</a></>
        : <>Squeeze Momentum by <a href="https://www.tradingview.com/script/nqQ1DT5a-Squeeze-Momentum-Indicator-LazyBear/" target="_blank" rel="noreferrer">LazyBear</a></>}
    </p>
  </Dialog>;
}

function SettingsForm({ fields, kind, values, original, busy, save, onClose }: {
  fields: Field[]; kind: ResearchIndicatorId; values: Settings; original: Field[]; busy: boolean;
  save: (kind: ResearchIndicatorId, draft: Settings) => Promise<boolean>; onClose: () => void;
}) {
  const [draft, setDraft] = useState(values);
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
    if (await save(kind, draft)) onClose();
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
    <div className="research-settings-actions">
      <Button type="button" onClick={() => reset(true)} disabled={busy}>Original Pine defaults</Button>
      <Button type="button" onClick={() => reset(false)} disabled={busy}>Reset to Tradely Research</Button>
      {isSqueeze && <Button type="button" onClick={() => setDraft(previous => ({ ...previous, ...lazyBearColors }))} disabled={busy}>LazyBear colors</Button>}
      <Button type="button" onClick={onClose} disabled={busy}>Cancel</Button>
      <Button type="submit" variant="primary" loading={busy}>Apply</Button>
    </div>
  </form>;
}
