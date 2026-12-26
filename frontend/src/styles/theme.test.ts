import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
// @ts-expect-error plain ESM build script without type declarations
import { renderThemeCss } from '../../scripts/build-theme.mjs';
import tokensJson from './tokens.json';

const root = resolve(__dirname, '..', '..');

describe('theme tokens', () => {
  it('keeps theme.css in sync with tokens.json (run: node scripts/build-theme.mjs)', () => {
    const generated = renderThemeCss(tokensJson) as string;
    const onDisk = readFileSync(resolve(root, 'src/styles/theme.css'), 'utf8');
    expect(onDisk).toBe(generated);
  });

  it('defines the same semantic color keys for both themes', () => {
    const dark = Object.keys(tokensJson.themes.dark.colors).sort();
    const light = Object.keys(tokensJson.themes.light.colors).sort();
    expect(light).toEqual(dark);
    expect(Object.keys(tokensJson.themes.light.chart).sort()).toEqual(Object.keys(tokensJson.themes.dark.chart).sort());
  });

  it('defaults to dark and persists an explicit choice', async () => {
    const store = new Map<string, string>();
    vi.stubGlobal('window', {
      localStorage: {
        getItem: (key: string) => store.get(key) ?? null,
        setItem: (key: string, value: string) => store.set(key, value),
      },
    });
    vi.stubGlobal('document', { documentElement: { dataset: {} as Record<string, string> }, querySelector: () => null });
    const theme = await import('./theme');
    expect(theme.readStoredTheme()).toBe('dark');
    store.set('tradely.theme', 'light');
    expect(theme.readStoredTheme()).toBe('light');
    store.set('tradely.theme', 'purple');
    expect(theme.readStoredTheme()).toBe('dark');
    const seen: string[] = [];
    const off = theme.subscribeTheme((mode) => seen.push(mode));
    theme.setThemeMode('light');
    off();
    theme.setThemeMode('dark');
    expect(seen).toEqual(['light']);
    expect(theme.tokens.chart.candleUp).toBe(tokensJson.themes.dark.chart.candleUp);
    vi.unstubAllGlobals();
  });
});

afterEach(() => vi.restoreAllMocks());
