import { useRef, useState } from 'react';
import {
  catalogStorageKey, defaultEntry, parseCatalog, validateStudySettings,
  type CatalogEntry, type CatalogId, type CatalogPreset, type CatalogStore, type ComparisonInstrument, type StudyId,
} from '../indicators/indicatorCatalog';
import type { ResearchIndicatorId, Settings } from '../indicators/preferences';

function read(): CatalogStore {
  try { return parseCatalog(localStorage.getItem(catalogStorageKey)); } catch { return parseCatalog(null); }
}

export function useIndicatorCatalog() {
  const [store, setStore] = useState(read);
  const latest = useRef(store);
  const [storageError, setStorageError] = useState(false);
  function commit(next: CatalogStore) {
    latest.current = next;
    setStore(next);
    try {
      localStorage.setItem(catalogStorageKey, JSON.stringify(next));
      setStorageError(false);
      return true;
    } catch {
      setStorageError(true);
      return false;
    }
  }
  function update(id: CatalogId, change: Partial<CatalogEntry>) {
    const current = latest.current;
    return commit({ ...current, entries: { ...current.entries, [id]: { ...current.entries[id], ...change } } });
  }
  function savePreset(name: string, research: Record<ResearchIndicatorId, Settings>) {
    const title = name.trim();
    if (!title || title.length > 50) throw new Error('Enter a name up to 50 characters.');
    const current = latest.current;
    const existing = current.presets.filter(item => item.name.toLowerCase() !== title.toLowerCase());
    if (existing.length >= 20) throw new Error('Remove a preset before saving another.');
    const preset = { name: title, entries: current.entries, comparison: current.comparison, research };
    commit({ ...current, presets: [...existing, preset] });
  }
  return {
    ...store, storageError,
    setEnabled: (id: CatalogId, enabled: boolean) => update(id, enabled ? { enabled, visible: true } : { enabled }),
    setVisible: (id: CatalogId, visible: boolean) => update(id, { visible }),
    saveStudy: (id: StudyId, values: Settings, comparison?: ComparisonInstrument) => {
      const current = latest.current;
      const settings = validateStudySettings(id, values);
      return commit({ ...current, comparison, entries: { ...current.entries, [id]: { ...current.entries[id], values: settings } } });
    },
    remove: (id: CatalogId) => update(id, { ...defaultEntry(id), enabled: false }),
    savePreset,
    restorePreset: ({ entries, comparison }: CatalogPreset) => commit({ ...latest.current, entries, comparison }),
    removePreset: (name: string) => commit({ ...latest.current, presets: latest.current.presets.filter(item => item.name !== name) }),
  };
}
