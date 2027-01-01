import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { apiRequest } from '../../../services/api';
import { intervalSecondsFor, type ReconciledCandle } from '../candleReconcile';
import type { DrawingSurface } from './DrawingPrimitive';
import { StudyPrimitive } from './StudyPrimitive';
import { sessionDefaults, sessionSpans, validTime, validTimezone, type SessionSettings, type SessionWindow } from './chartSessions';
import { profileDefaults, type VolumeProfileSettings } from './volumeProfile';
import type { Drawing } from './drawingStore';

const cacheKey = 'tradely.chart-studies.v1';
const noWindows: SessionWindow[] = [];
const day = 86_400;
interface StudySettings { profile: VolumeProfileSettings; sessions: SessionSettings }
interface Calendar {
  instrument_id: string;
  status: 'available' | 'partial' | 'continuous' | 'unavailable';
  calendar: string | null;
  windows: SessionWindow[];
}
const color = (value: unknown) => typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value);
const inRange = (number: unknown, min: number, max: number) => typeof number === 'number' && number >= min && number <= max;
function loadSettings(): StudySettings {
  try {
    const value = JSON.parse(localStorage.getItem(cacheKey) ?? '{}') as Partial<StudySettings>;
    const stored = value.profile;
    const profile = stored && inRange(stored.bins, 4, 120) && inRange(stored.valueArea, 1, 100) && inRange(stored.width, .05, .65)
      && inRange(stored.opacity, .1, 1) && color(stored.color) && color(stored.areaColor) ? stored : profileDefaults;
    const sessions = value.sessions;
    if (!sessions || !inRange(sessions.opacity, .01, .5) || !Array.isArray(sessions.rules)) return { profile, sessions: sessionDefaults };
    return { profile, sessions: { opacity: sessions.opacity, labels: sessions.labels === true, rules: sessionDefaults.rules.map(original => {
      const rule = sessions.rules.find(rule => rule?.id === original.id);
      return rule && color(rule.color) && typeof rule.enabled === 'boolean' && (rule.id === 'exchange'
        || (validTime(rule.start) && validTime(rule.end) && validTimezone(rule.timezone))) ? { ...rule, label: original.label } : original;
    }) } };
  } catch { return { profile: profileDefaults, sessions: sessionDefaults }; }
}

export function useChartStudies({ surface, candles, instrumentId, timeframe, displayed, showProfile, showSessions, alertLines }: {
  surface: DrawingSurface | null; candles: readonly ReconciledCandle[]; instrumentId: string; timeframe: string;
  displayed: readonly Drawing[]; showProfile: boolean; showSessions: boolean; alertLines: readonly { price: number; color: string }[];
}) {
  const [settings, setSettings] = useState(loadSettings);
  const [calendar, setCalendar] = useState<{ key: string; data?: Calendar; reason?: string }>();
  const [calendarAttempt, retryCalendar] = useState(0);
  const last = candles.at(-1)?.time;
  const first = candles[0]?.time;
  const intraday = (intervalSecondsFor(timeframe) ?? day) < day;
  const hasExchange = settings.sessions.rules.some(rule => rule.id === 'exchange' && rule.enabled);
  const start = first === undefined ? undefined : Math.floor(first / day) * day;
  const end = last === undefined ? undefined : Math.floor(last / day) * day + day - 1;
  const connect = showSessions && intraday && hasExchange && !!instrumentId && start !== undefined && end !== undefined;
  const calendarKey = connect ? JSON.stringify([instrumentId, start, end, calendarAttempt]) : '';
  const calendarData = calendar?.key === calendarKey ? calendar.data : undefined;

  useEffect(() => {
    if (!calendarKey) return;
    const controller = new AbortController();
    void apiRequest<Calendar>('/api/market/session-windows', {
      query: { instrument_id: instrumentId, start, end }, signal: controller.signal, timeoutMs: 7000,
    }).then(data => {
      if (data.instrument_id !== instrumentId || !Array.isArray(data.windows)) throw Error('Unexpected exchange calendar response.');
      if (!controller.signal.aborted) setCalendar({ key: calendarKey, data });
    }).catch(() => {
      if (!controller.signal.aborted) setCalendar({ key: calendarKey, reason: 'Exchange calendar unavailable.' });
    });
    return () => controller.abort();
  }, [calendarKey, instrumentId, start, end]);

  const exchangeWindows = calendarData?.windows ?? noWindows;
  const sessionCache = useRef<{ candles: readonly ReconciledCandle[]; settings: SessionSettings; exchange: SessionWindow[];
    value: ReturnType<typeof sessionSpans> } | undefined>(undefined);
  const spans = useMemo(() => {
    if (!showSessions || !intraday) return [];
    const previous = sessionCache.current;
    if (previous?.settings === settings.sessions && previous.exchange === exchangeWindows && previous.candles.length === candles.length
      && previous.candles.every((old, index) => old.time === candles[index].time)) return previous.value;
    const value = sessionSpans(candles, settings.sessions, exchangeWindows).sort((a, b) => a.start - b.start);
    sessionCache.current = { candles, settings: settings.sessions, exchange: exchangeWindows, value };
    return value;
  }, [showSessions, intraday, candles, settings.sessions, exchangeWindows]);
  const active = showProfile || showSessions || displayed.some(item => item.kind === 'fixedProfile') || alertLines.length > 0;
  const primitive = useRef<StudyPrimitive | null>(null);
  useLayoutEffect(() => {
    if (!surface || !active) return;
    const attached = new StudyPrimitive(surface);
    primitive.current = attached;
    surface.pane.attachPrimitive(attached);
    return () => {
      primitive.current = null;
      try { surface.pane.detachPrimitive(attached); } catch { /* The chart may have disposed the pane. */ }
    };
  }, [surface, active]);
  useLayoutEffect(() => primitive.current?.set({
    candles, visibleProfile: showProfile, profile: settings.profile,
    fixedProfiles: displayed.filter(item => item.kind === 'fixedProfile' && item.visible),
    sessions: spans, opacity: settings.sessions.opacity, labels: settings.sessions.labels, alertLines,
  }), [surface, active, candles, displayed, showProfile, settings, spans, alertLines]);

  useEffect(() => {
    try { localStorage.setItem(cacheKey, JSON.stringify(settings)); } catch { /* Per-browser settings remain in memory. */ }
  }, [settings]);
  const calendarIssue = !calendarKey ? undefined
    : calendarData?.status === 'partial' ? 'The exchange calendar covers part of the loaded history.'
      : calendarData?.status === 'unavailable' ? 'This listing has no regular-session calendar.'
        : calendarData?.status === 'continuous' ? 'This listing trades continuously.'
          : calendar?.key === calendarKey ? calendar.reason : 'Loading exchange calendar…';
  return { settings, setSettings, intraday, calendarIssue, calendarError: calendar?.key === calendarKey && Boolean(calendar.reason),
    calendarName: calendarData?.calendar, retryCalendar: () => retryCalendar(attempt => attempt + 1) };
}

export type ChartStudies = ReturnType<typeof useChartStudies>;
