import { useState } from 'react';
import { SettingControl } from '../analysis/IndicatorSettings';
import { Button } from '../common/Button';
import { Dialog } from '../common/Dialog';
import type { Field, ResearchIndicatorId, Settings } from '../../indicators/preferences';
import { originalSmcFields, parseSettings, researchFields, researchKinds } from '../../indicators/researchSettings';
import { lazyBearColors, researchIndicators } from '../../indicators/researchRegistry';
import type { useResearchIndicators } from '../../hooks/useResearchIndicators';

export function ResearchIndicatorSettings({ model, onClose }: {
  model: ReturnType<typeof useResearchIndicators>; onClose: () => void;
}) {
  const [kind, setKind] = useState<ResearchIndicatorId>(researchKinds[0]);
  const { status, values, canSave, temporary, save, applyForSession, retry } = model;
  const loading = status.phase === 'loading';
  const busy = status.phase === 'saving';
  const unavailable = status.phase === 'incompatible' || status.phase === 'request-failed';
  return <Dialog title="Indicators" className="research-settings" onClose={onClose} busy={busy}>
    <div className="symbol-categories" aria-label="Indicator packages">
      {researchKinds.map(item => <button key={item} type="button" aria-pressed={item === kind} disabled={busy}
        onClick={() => setKind(item)}>{researchIndicators[item].name}</button>)}
    </div>
    {loading && <p role="status">Loading settings…</p>}
    {unavailable && <div role="alert" className="research-settings-notice">
      <p>Saved settings unavailable. {status.reason} Changes can be applied for this session.</p>
      <Button type="button" onClick={retry}>Retry loading settings</Button>
    </div>}
    {status.phase === 'save-failed' && <p role="alert">Settings were not saved. {status.reason}</p>}
    {temporary[kind] && <p role="status">This chart is using session-only settings.</p>}
    {!loading && <SettingsForm key={kind} fields={researchFields[kind]} kind={kind} values={values[kind]}
      original={originalSmcFields} busy={busy} save={save} canSave={canSave} applyForSession={applyForSession}
      onClose={onClose} />}
    <p className="mt-2 text-2xs text-terminal-muted">
      {kind === 'superview_smc_v1' ? <>SMC © LuxAlgo · <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/" target="_blank" rel="noreferrer">CC BY-NC-SA 4.0</a></>
        : <>Squeeze Momentum by <a href="https://www.tradingview.com/script/nqQ1DT5a-Squeeze-Momentum-Indicator-LazyBear/" target="_blank" rel="noreferrer">LazyBear</a></>}
    </p>
  </Dialog>;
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
