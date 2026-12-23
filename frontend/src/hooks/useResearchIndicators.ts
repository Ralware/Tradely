import { useEffect, useState } from 'react';
import { apiRequest } from '../services/api';
import { preferencesPath, savePreferences, type ResearchIndicatorId, type Settings } from '../indicators/preferences';
import { parseResearchPreferences, parseSettings, researchDefaults, researchKinds } from '../indicators/researchSettings';

type Status =
  | { phase: 'loading' | 'ready' | 'saving' }
  | { phase: 'incompatible' | 'request-failed' | 'save-failed'; reason: string };
const defaults = {
  superview_smc_v1: researchDefaults('superview_smc_v1'),
  superview_squeeze_v1: researchDefaults('superview_squeeze_v1'),
};
const reason = (error: unknown) => error instanceof Error ? error.message : String(error);

export function useResearchIndicators() {
  const [persisted, setPersisted] = useState(defaults);
  const [temporary, setTemporary] = useState<Partial<typeof defaults>>({});
  const [status, setStatus] = useState<Status>({ phase: 'loading' });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    void apiRequest<unknown>(preferencesPath, { signal: controller.signal, timeoutMs: 10_000 }).then(payload => {
      if (controller.signal.aborted) return;
      try {
        const loaded = parseResearchPreferences(payload);
        // Matching server defaults must not reset incremental calculators
        // after the initial chart has already consumed the full history.
        setPersisted(previous => {
          const next = { ...loaded };
          for (const kind of researchKinds) {
            if (Object.keys(loaded[kind]).every(key => loaded[kind][key] === previous[kind][key])) {
              next[kind] = previous[kind];
            }
          }
          return next;
        });
        setStatus({ phase: 'ready' });
      } catch (error) {
        setStatus({ phase: 'incompatible', reason: reason(error) });
      }
    }, error => {
      if (!controller.signal.aborted) setStatus({ phase: 'request-failed', reason: reason(error) });
    });
    return () => controller.abort();
  }, [attempt]);

  const canSave = status.phase === 'ready' || status.phase === 'save-failed';
  const values = {
    superview_smc_v1: temporary.superview_smc_v1 ? { ...persisted.superview_smc_v1, ...temporary.superview_smc_v1 } : persisted.superview_smc_v1,
    superview_squeeze_v1: temporary.superview_squeeze_v1 ? { ...persisted.superview_squeeze_v1, ...temporary.superview_squeeze_v1 } : persisted.superview_squeeze_v1,
  };

  async function save(kind: ResearchIndicatorId, draft: Settings): Promise<boolean> {
    try {
      const validated = parseSettings(kind, draft);
      if (!canSave) return false;
      setStatus({ phase: 'saving' });
      const changes = Object.fromEntries(Object.entries(validated).filter(([key, value]) => persisted[kind][key] !== value));
      if (Object.keys(changes).length) {
        const stored = parseSettings(kind, await savePreferences(kind, changes));
        setPersisted(current => ({ ...current, [kind]: stored }));
      }
      setTemporary(current => ({ ...current, [kind]: undefined }));
      setStatus({ phase: 'ready' });
      return true;
    } catch (error) {
      setStatus({ phase: 'save-failed', reason: reason(error) });
      return false;
    }
  }

  function sessionChanges(kind: ResearchIndicatorId, draft: Settings) {
    const validated = parseSettings(kind, draft);
    const changes = Object.fromEntries(Object.entries(validated).filter(([key, value]) => persisted[kind][key] !== value));
    return Object.keys(changes).length ? changes : undefined;
  }

  function applyForSession(kind: ResearchIndicatorId, draft: Settings) {
    const changes = sessionChanges(kind, draft);
    setTemporary(current => ({ ...current, [kind]: changes }));
  }

  function applyPresetForSession(preset: typeof defaults) {
    setTemporary(Object.fromEntries(researchKinds.map(kind => [kind, sessionChanges(kind, preset[kind])])));
  }

  return { values,
    status, canSave, temporary, save, applyForSession, applyPresetForSession,
    retry: () => { setStatus({ phase: 'loading' }); setAttempt(value => value + 1); },
  };
}
