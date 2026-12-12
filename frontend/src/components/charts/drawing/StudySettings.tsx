import { useState, type FormEvent } from 'react';
import { Button } from '../../common/Button';
import { DateTimeField } from '../../common/DateTimeField';
import { Dialog } from '../../common/Dialog';
import { Input } from '../../common/Field';
import { Icon } from '../../common/Icon';
import { Select } from '../../common/Select';
import type { ChartStudies } from './useChartStudies';
import type { ChartAlerts, PriceAlert } from './usePriceAlerts';
import { validTime, validTimezone, type SessionRule } from './chartSessions';
import { drawingColors } from './drawingStore';

const palette = [
  ...drawingColors.map((value, i) => ({ value, label: ['Sky', 'Amber', 'Gold', 'Mint', 'Rose', 'Lilac', 'White'][i] })),
  ...['#557696', '#67c7b6', '#548cee', '#a28af1', '#68c9a9', '#ffd184', '#dd909d'].map(value => ({ value, label: value })),
];
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const percent = (sizes: readonly number[]) => sizes.map(value => ({ value: String(value), label: Math.round(value * 100) + '%' }));

export function StudySettings({ studies, onClose, showProfile, onProfile, onFixedRange, showSessions, onSessions }: {
  studies: ChartStudies; onClose: () => void; showProfile: boolean; showSessions: boolean;
  onProfile: (enable: boolean) => void; onFixedRange?: () => void; onSessions: (enable: boolean) => void;
}) {
  const [section, setSection] = useState('profile');
  const [session, setSession] = useState('asia');
  const { settings, setSettings } = studies;
  const rule = settings.sessions.rules.find(rule => rule.id === session);
  return <Dialog title="Chart studies" onClose={onClose}>
    <div className="research-drawing-form">
      <div className="research-study-tabs" role="group" aria-label="Chart study">
        <button type="button" aria-pressed={section === 'profile'} onClick={() => setSection('profile')}>Volume profile</button>
        <button type="button" aria-pressed={section === 'sessions'} onClick={() => setSection('sessions')}>Market sessions</button>
      </div>
      {section === 'profile' ? <>
        <label><input type="checkbox" checked={showProfile} onChange={event => onProfile(event.target.checked)} /> Visible-range volume profile</label>
        <p>Estimated from reported OHLCV. Each candle's volume is distributed uniformly between its low and high.</p>
        <div className="research-study-grid">
          <Select label="Price bins" value={String(settings.profile.bins)} options={[12, 20, 28, 40, 56, 80, 120].map(value => ({ value: String(value), label: String(value) }))}
            onChange={event => setSettings(old => ({ ...old, profile: { ...old.profile, bins: Number(event.target.value) } }))} />
          <Select label="Value area" value={String(settings.profile.valueArea / 100)} options={percent([.5, .6, .7, .8, .9, 1])}
            onChange={event => setSettings(old => ({ ...old, profile: { ...old.profile, valueArea: Number(event.target.value) * 100 } }))} />
          <Select label="Profile width" value={String(settings.profile.width)} options={percent([.12, .18, .24, .32, .4, .55])}
            onChange={event => setSettings(old => ({ ...old, profile: { ...old.profile, width: Number(event.target.value) } }))} />
          <Select label="Profile opacity" value={String(settings.profile.opacity)} options={percent([.2, .35, .5, .65, .8, 1])}
            onChange={event => setSettings(old => ({ ...old, profile: { ...old.profile, opacity: Number(event.target.value) } }))} />
          <Select label="Outside value area" value={settings.profile.color} options={palette}
            onChange={event => setSettings(old => ({ ...old, profile: { ...old.profile, color: event.target.value } }))} />
          <Select label="Inside value area" value={settings.profile.areaColor} options={palette}
            onChange={event => setSettings(old => ({ ...old, profile: { ...old.profile, areaColor: event.target.value } }))} />
        </div>
        <Button type="button" disabled={!onFixedRange} onClick={onFixedRange}>Draw fixed-range profile</Button>
      </> : <>
        <label><input type="checkbox" checked={showSessions} onChange={event => onSessions(event.target.checked)} /> Highlight market sessions</label>
        {!studies.intraday && <p>Session windows appear on intraday charts.</p>}
        <div className="research-study-grid">
          <label><input type="checkbox" checked={settings.sessions.labels}
            onChange={event => setSettings(old => ({ ...old, sessions: { ...old.sessions, labels: event.target.checked } }))} /> Session labels</label>
          <Select label="Background opacity" value={String(settings.sessions.opacity)} options={percent([.04, .06, .09, .12, .18, .25, .35])}
            onChange={event => setSettings(old => ({ ...old, sessions: { ...old.sessions, opacity: Number(event.target.value) } }))} />
        </div>
        <Select label="Configure session" value={session} options={settings.sessions.rules.map(rule => ({ value: rule.id, label: rule.label }))}
          onChange={event => setSession(event.target.value)} />
        {rule && <SessionFields key={rule.id} rule={rule} change={changes => setSettings(old => ({
          ...old, sessions: { ...old.sessions, rules: old.sessions.rules.map(existing => existing.id === rule.id ? { ...existing, ...changes } : existing) },
        }))} />}
        {session === 'exchange' && studies.calendarName && <p>Calendar {studies.calendarName}. Holidays, early closes and breaks follow the published calendar.</p>}
        {session === 'exchange' && studies.calendarIssue && <p role="status">{studies.calendarIssue}</p>}
        {session === 'exchange' && studies.calendarError && <Button onClick={studies.retryCalendar}>Retry calendar</Button>}
      </>}
      <Button variant="primary" onClick={onClose}>Done</Button>
    </div>
  </Dialog>;
}

function SessionFields({ rule, change }: { rule: SessionRule; change: (update: Partial<SessionRule>) => void }) {
  const [zone, setZone] = useState(rule.timezone);
  const [start, setStart] = useState(rule.start);
  const [end, setEnd] = useState(rule.end);
  const [error, setError] = useState<string>();
  function apply(event: FormEvent) {
    event.preventDefault();
    if (!validTimezone(zone.trim()) || !validTime(start) || !validTime(end) || start === end) {
      setError('Enter an IANA timezone and different start and end times in HH:MM format.');
      return;
    }
    change({ timezone: zone.trim(), start, end });
    setError(undefined);
  }
  return <>
    <label><input type="checkbox" checked={rule.enabled} onChange={event => change({ enabled: event.target.checked })} /> Show {rule.label}</label>
    <Select label="Session color" value={rule.color} options={palette} onChange={event => change({ color: event.target.value })} />
    {rule.id !== 'exchange' && <form onSubmit={apply} className="research-drawing-form">
      <Input label="IANA timezone" value={zone} onChange={event => setZone(event.target.value)} />
      <div className="research-study-grid">
        <Input label="Local start" value={start} onChange={event => setStart(event.target.value)} placeholder="09:30" />
        <Input label="Local end" value={end} onChange={event => setEnd(event.target.value)} placeholder="16:00" />
      </div>
      {error && <span role="alert">{error}</span>}
      <Button type="submit">Apply session hours</Button>
    </form>}
  </>;
}

export function PriceAlertSettings({ model, price, onClose }: { model: ChartAlerts; price?: number; onClose: () => void }) {
  const [edit, setEdit] = useState<PriceAlert>();
  const [formKey, setFormKey] = useState(0);
  return <Dialog title="Price alerts" onClose={onClose}>
    <div className="research-drawing-form">
      <p>Browser monitoring runs while SuperView is open on this instrument with live observations. Alert history is stored in this browser.</p>
      {!model.enabled && <p role="status">Live alerts are paused. Return to the verified live chart to make changes.</p>}
      {model.enabled && <AlertForm key={formKey} item={edit} price={price} model={model} done={() => { setEdit(undefined); setFormKey(key => key + 1); }} />}
      {model.scoped.length > 0 && <h3>Alert history</h3>}
      {model.scoped.slice().reverse().map(item => <div className="research-drawing-list-row" key={item.id}>
        <button type="button" disabled={!model.enabled || !!item.triggered} onClick={() => { setEdit(item); setFormKey(key => key + 1); }}>
          Cross {item.direction} {item.price}
        </button>
        <span>{item.triggered ? dateFormat.format(item.triggered.at) + ' · ' + item.triggered.price
          : item.expires !== undefined && item.expires <= model.now ? 'Expired' : model.enabled ? 'Active' : 'Paused'}</span>
        <button type="button" aria-label={'Remove alert ' + item.price} onClick={() => model.removeAlert(item.id)}><Icon name="trash" size={15} /></button>
      </div>)}
      <Button onClick={onClose}>Done</Button>
    </div>
  </Dialog>;
}

function AlertForm({ item, price, model, done }: { item?: PriceAlert; price?: number; model: ChartAlerts; done: () => void }) {
  const [level, setLevel] = useState(String(item?.price ?? price ?? ''));
  const [direction, setDirection] = useState<PriceAlert['direction']>(item?.direction ?? 'above');
  const [hasExpiry, setHasExpiry] = useState(item?.expires !== undefined);
  const [expiration, setExpiration] = useState(item?.expires ? new Date(item.expires).toISOString().slice(0, 16).replace('T', ' ') : '');
  const [error, setError] = useState<string>();
  function save(event: FormEvent) {
    event.preventDefault();
    const price = Number(level.trim());
    const expires = hasExpiry ? Date.parse(expiration.replace(' ', 'T') + 'Z') : undefined;
    if (!level.trim() || !Number.isFinite(price)) { setError('Enter a valid price level.'); return; }
    if (hasExpiry && (!expires || expires <= Date.now())) { setError('Enter a future expiration in UTC.'); return; }
    model.saveAlert({ price, direction, expires }, item?.id);
    done();
  }
  return <form className="research-drawing-form" onSubmit={save}>
    <div className="research-study-grid">
      <Select label="Condition" value={direction} options={[{ value: 'above', label: 'Cross above' }, { value: 'below', label: 'Cross below' }]}
        onChange={event => setDirection(event.target.value as PriceAlert['direction'])} />
      <Input label="Price level" inputMode="decimal" value={level} onChange={event => setLevel(event.target.value)} required />
    </div>
    <label><input type="checkbox" checked={hasExpiry} onChange={event => setHasExpiry(event.target.checked)} /> Add expiration</label>
    {hasExpiry && <DateTimeField value={expiration} onChange={setExpiration} />}
    {error && <p role="alert">{error}</p>}
    <Button variant="primary" type="submit">{item ? 'Save alert' : 'Create alert'}</Button>
  </form>;
}
