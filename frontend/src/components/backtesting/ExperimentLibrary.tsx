import { useEffect, useState } from 'react';
import { backtestService } from '../../services/backtestService';
import type { BacktestRegistry, ExperimentRecord } from '../../types/api';
import { Button } from '../common/Button';
import { DateField } from '../common/DateField';
import { Input, Select } from '../common/Field';

export function ExperimentLibrary({ active, revision, registry, reopen, removed }: {
  active: boolean; revision?: string; registry?: BacktestRegistry;
  reopen: (id: string) => Promise<void>;
  removed: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [interval, setInterval] = useState('');
  const [variant, setVariant] = useState('');
  const [strategy, setStrategy] = useState('');
  const [from, setFrom] = useState('');
  const [through, setThrough] = useState('');
  const [offset, setOffset] = useState(0);
  const [records, setRecords] = useState<{ items: ExperimentRecord[]; total: number }>();
  const [editing, setEditing] = useState<ExperimentRecord>();
  const [deleting, setDeleting] = useState<ExperimentRecord>();
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void backtestService.list(controller.signal, {
        offset, query: search, interval, variant, strategy, start: from, end: through,
      }).then(value => {
        if (controller.signal.aborted) return;
        setRecords(value);
        setError('');
      }).catch((failure: unknown) => {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Experiment library unavailable.');
      });
    }, search ? 200 : 0);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [open, offset, search, interval, variant, strategy, from, through, revision, refresh]);

  async function remove() {
    if (!deleting || saving) return;
    setSaving(true);
    setError('');
    try {
      await backtestService.remove(deleting.id);
      removed(deleting.id);
      if (records?.items.length === 1 && offset > 0) setOffset(offset - 30);
      setDeleting(undefined);
      setRefresh(value => value + 1);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not remove the experiment.');
    } finally {
      setSaving(false);
    }
  }

  async function saveNotes() {
    if (!editing || saving) return;
    setSaving(true);
    setError('');
    try {
      const updated = await backtestService.annotate(editing.id, editing.title ?? '', editing.notes ?? '');
      setRecords(current => current && ({
        ...current, items: current.items.map(item => item.id === updated.id ? { ...item, ...updated } : item),
      }));
      setEditing(undefined);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not save the research notes.');
    } finally {
      setSaving(false);
    }
  }

  return <details className="mt-2 text-xs text-terminal-muted" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer">Recent experiments</summary>
    <div className="mt-2 space-y-2">
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        <Input label="Search experiments" placeholder="Instrument, name or notes" value={search} maxLength={80}
          onChange={event => { setSearch(event.target.value); setOffset(0); }} />
        <Select label="Filter timeframe" value={interval} options={[
          { value: '', label: 'Any timeframe' }, ...['1d', '4h', '1h', '2h', '1wk'].map(value => ({ value, label: value.toUpperCase() })),
        ]} onChange={event => { setInterval(event.target.value); setOffset(0); }} />
        <Select label="Filter variant" value={variant} options={[
          { value: '', label: 'Any variant' }, ...['A', 'B', 'C'].map(value => ({ value, label: value })),
        ]} onChange={event => { setVariant(event.target.value); setOffset(0); }} />
        <Select label="Filter strategy" value={strategy} options={[
          { value: '', label: 'Any strategy' }, ...(registry?.strategies ?? []).map(item => ({ value: item.id, label: item.name })),
        ]} onChange={event => { setStrategy(event.target.value); setOffset(0); }} />
        <DateField label="Evaluation starts on or after" value={from}
          onChange={date => { setFrom(date); setOffset(0); }} />
        <DateField label="Evaluation ends on or before" value={through}
          onChange={date => { setThrough(date); setOffset(0); }} />
      </div>
      {(from || through) && <Button type="button" onClick={() => { setFrom(''); setThrough(''); setOffset(0); }}>
        Clear evaluation dates
      </Button>}
      {error && <p className="text-terminal-amber" role="alert">{error}</p>}
      {records?.total === 0 && <p>No matching experiments.</p>}
      {records?.items.map(item => <div key={item.id} className="flex flex-wrap items-center gap-2 border-b border-terminal-borderSoft py-1">
        <button type="button" disabled={active} className="min-w-0 flex-1 break-words text-left hover:text-terminal-text"
          onClick={() => void reopen(item.id)}>
          {item.damaged ? `Damaged experiment ${item.id.slice(0, 8)}`
            : `${item.symbol ?? 'Experiment'} · ${item.interval?.toUpperCase() ?? '—'} · ${item.title || item.effective_start?.slice(0, 10) || item.id.slice(0, 8)}`}
        </button>
        {!item.damaged && <Button type="button" onClick={() => setEditing(item)}>Name and notes</Button>}
      </div>)}
      {editing && <div className="space-y-2 rounded border border-terminal-border p-2">
        <Input label="Experiment name" value={editing.title ?? ''} maxLength={100}
          onChange={event => setEditing({ ...editing, title: event.target.value })} />
        <label className="block">Research notes
          <textarea className="control mt-1 min-h-16 w-full" maxLength={1200} value={editing.notes ?? ''}
            onChange={event => setEditing({ ...editing, notes: event.target.value })} />
        </label>
        <div className="flex gap-2">
          <Button type="button" disabled={saving} onClick={() => void saveNotes()}>Save notes</Button>
          <Button type="button" disabled={saving} onClick={() => setEditing(undefined)}>Close editor</Button>
          <Button type="button" disabled={saving || active} onClick={() => {
            setDeleting(editing);
            setEditing(undefined);
          }}>Remove experiment</Button>
        </div>
      </div>}
      {deleting && <div className="space-y-2 rounded border border-terminal-border p-2" role="group" aria-label="Remove experiment">
        <p>Remove {deleting.title || deleting.symbol || deleting.id.slice(0, 8)} from the library? Its saved inputs remain on disk for recovery.</p>
        <div className="flex gap-2">
          <Button type="button" disabled={saving || active} onClick={() => void remove()}>Confirm removal</Button>
          <Button type="button" disabled={saving} onClick={() => setDeleting(undefined)}>Keep experiment</Button>
        </div>
      </div>}
      {records && records.total > 30 && <div className="flex items-center gap-2">
        <Button type="button" disabled={offset === 0} onClick={() => setOffset(offset - 30)}>Previous</Button>
        <Button type="button" disabled={offset + 30 >= records.total} onClick={() => setOffset(offset + 30)}>Next</Button>
        <span>{Math.min(offset + 1, records.total)}–{Math.min(offset + 30, records.total)} of {records.total}</span>
      </div>}
    </div>
  </details>;
}
