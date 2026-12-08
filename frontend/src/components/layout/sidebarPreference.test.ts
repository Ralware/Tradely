import { afterEach, expect, test, vi } from 'vitest';
import { readSidebarExpanded, saveSidebarExpanded } from './sidebarPreference';

afterEach(() => vi.unstubAllGlobals());

test('uses a collapsed default and round-trips a stored expansion preference', () => {
  const storage = new Map<string, string>();
  vi.stubGlobal('window', { localStorage: { getItem: storage.get.bind(storage), setItem: storage.set.bind(storage) } });
  expect(readSidebarExpanded()).toBe(false);
  saveSidebarExpanded(true);
  expect(readSidebarExpanded()).toBe(true);
  saveSidebarExpanded(false);
  expect(readSidebarExpanded()).toBe(false);
  storage.set('tradely:sidebar-expanded:v1', '{bad data');
  expect(readSidebarExpanded()).toBe(false);
});

test('works when the browser blocks access to storage', () => {
  vi.stubGlobal('window', {
    get localStorage() { throw new DOMException('Storage blocked', 'SecurityError'); },
  });
  expect(readSidebarExpanded()).toBe(false);
  expect(() => saveSidebarExpanded(true)).not.toThrow();
});
