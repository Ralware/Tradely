import type { ReconciledCandle } from '../candleReconcile';

export interface SessionRule { id: string; label: string; enabled: boolean; timezone: string; start: string; end: string; color: string }
export interface SessionSettings { labels: boolean; opacity: number; rules: SessionRule[] }
export interface SessionWindow { start: number; end: number }
export interface SessionSpan extends SessionWindow { color: string; label: string }

export const sessionDefaults: SessionSettings = {
  labels: true, opacity: .09,
  rules: [
    { id: 'asia', label: 'Asia', enabled: true, timezone: 'Asia/Tokyo', start: '09:00', end: '17:00', color: '#548cee' },
    { id: 'london', label: 'London', enabled: true, timezone: 'Europe/London', start: '08:00', end: '16:30', color: '#a28af1' },
    { id: 'newYork', label: 'New York', enabled: true, timezone: 'America/New_York', start: '09:30', end: '16:00', color: '#68c9a9' },
    { id: 'exchange', label: 'Exchange regular', enabled: false, timezone: 'Exchange', start: '', end: '', color: '#ffd184' },
    { id: 'custom', label: 'Custom', enabled: false, timezone: 'UTC', start: '00:00', end: '06:00', color: '#dd909d' },
  ],
};
const formatters = new Map<string, Intl.DateTimeFormat>();
export const validTime = (time: string) => /^([01]\d|2[0-3]):[0-5]\d$/.test(time);
export function validTimezone(timezone: string) {
  try { new Intl.DateTimeFormat('en-US', { timeZone: timezone }); return true; } catch { return false; }
}
function clock(time: number, zone: string): { day: string; minute: string } {
  let formatter = formatters.get(zone);
  if (!formatter) {
    formatter = new Intl.DateTimeFormat('sv-SE', { timeZone: zone, dateStyle: 'short', timeStyle: 'short', hourCycle: 'h23' });
    formatters.set(zone, formatter);
  }
  const result = formatter.format(new Date(time * 1000)).split(' ');
  return { day: result[0], minute: result[1] };
}

export function sessionSpans(candles: readonly ReconciledCandle[], settings: SessionSettings,
  windows: readonly SessionWindow[]): SessionSpan[] {
  const spans: SessionSpan[] = [];
  for (const rule of settings.rules) {
    if (!rule.enabled) continue;
    if (rule.id === 'exchange') {
      let index = 0;
      let current: SessionSpan | undefined;
      for (const bar of candles) {
        while (index < windows.length && windows[index].end <= bar.time) { index++; current = undefined; }
        const window = windows[index];
        if (!window) break;
        if (bar.time < window.start) continue;
        if (current) current.end = bar.time;
        else {
          current = { start: bar.time, end: bar.time, color: rule.color, label: rule.label };
          spans.push(current);
        }
      }
      continue;
    }
    if (!validTime(rule.start) || !validTime(rule.end) || !validTimezone(rule.timezone)) continue;
    let active: SessionSpan | undefined;
    let activeDay = '';
    for (const bar of candles) {
      const { day, minute } = clock(bar.time, rule.timezone);
      const overnight = rule.start > rule.end;
      const member = overnight ? minute >= rule.start || minute < rule.end : minute >= rule.start && minute < rule.end;
      if (!member) { active = undefined; continue; }
      const startDay = overnight && minute < rule.end
        ? new Date(Date.parse(day + 'T00:00:00Z') - 86400000).toISOString().slice(0, 10) : day;
      if (active && startDay === activeDay) active.end = bar.time;
      else {
        active = { start: bar.time, end: bar.time, color: rule.color, label: rule.label };
        activeDay = startDay;
        spans.push(active);
      }
    }
  }
  return spans;
}
