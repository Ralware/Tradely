import { afterEach, expect, it, vi } from 'vitest';
import { readSuperView, saveSuperView } from './superViewStore';

afterEach(() => vi.unstubAllGlobals());

it.each(['null', 'false', '[]', '{'])('falls back safely for stored %s', raw => {
  vi.stubGlobal('localStorage', { getItem: () => raw });
  expect(readSuperView()).toEqual({});
});

it('preserves valid preferences while discarding malformed fields on update', () => {
  let raw = JSON.stringify({ instrumentId: {}, interval: '1h', paneHeight: 'bad', grid: false, timezone: 'local' });
  vi.stubGlobal('localStorage', {
    getItem: () => raw,
    setItem: (_key: string, value: string) => { raw = value; },
  });
  saveSuperView({ chartType: 'line', paneHeight: 0.3 });
  expect(JSON.parse(raw)).toEqual({ interval: '1h', grid: false, chartType: 'line', paneHeight: 0.3 });
});
