import { useEffect, useState } from 'react';
import { getPreferences, savePreferences, type Preferences, type ResearchIndicatorId, type Settings } from '../indicators/preferences';

export function useResearchIndicators() {
  const [data, setData] = useState<Preferences>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    void getPreferences(controller.signal).then(value => {
      if (!controller.signal.aborted) setData(value);
    }).catch(reason => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : 'Indicator settings unavailable.');
    });
    return () => controller.abort();
  }, [attempt]);

  async function save(kind: ResearchIndicatorId, draft: Settings) {
    setBusy(true);
    setError(undefined);
    try {
      const values = await savePreferences(kind, draft);
      setData(value => value && ({ ...value, values: { ...value.values, [kind]: values } }));
      return true;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Settings could not be saved.');
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { data, busy, error, save, retry: () => { setError(undefined); setAttempt(value => value + 1); } };
}
