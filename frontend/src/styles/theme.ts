import { useSyncExternalStore } from 'react';
import tokensJson from './tokens.json';

export type ThemeMode = 'dark' | 'light';
export type ThemeColors = (typeof tokensJson)['themes']['dark']['colors'];
export type ChartColors = (typeof tokensJson)['themes']['dark']['chart'];

export const THEME_STORAGE_KEY = 'tradely.theme';
export const DEFAULT_THEME: ThemeMode = 'dark';

type Listener = (mode: ThemeMode) => void;
const listeners = new Set<Listener>();

export function isThemeMode(value: unknown): value is ThemeMode {
  return value === 'dark' || value === 'light';
}

/** Stored preference, falling back to the dark default. Never reads matchMedia: dark is the default. */
export function readStoredTheme(): ThemeMode {
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    return isThemeMode(stored) ? stored : DEFAULT_THEME;
  } catch {
    return DEFAULT_THEME;
  }
}

function currentAttribute(): ThemeMode {
  const value = typeof document === 'undefined' ? undefined : document.documentElement?.dataset?.theme;
  return isThemeMode(value) ? value : DEFAULT_THEME;
}

export function getThemeMode(): ThemeMode {
  return currentAttribute();
}

export function setThemeMode(mode: ThemeMode): void {
  if (typeof document === 'undefined') return;
  const root = document.documentElement;
  root.dataset.theme = mode;
  const meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
  if (meta) meta.content = tokensJson.themes[mode].colors.bg;
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, mode);
  } catch {
    /* storage unavailable: the choice still applies to this session */
  }
  listeners.forEach((listener) => listener(mode));
}

export function subscribeTheme(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Current palette. Properties are getters, so reads always reflect the active theme. */
function palette<T extends object>(select: (mode: ThemeMode) => T): T {
  return new Proxy({} as T, {
    get: (_target, key) => Reflect.get(select(currentAttribute()), key),
    has: (_target, key) => key in select(currentAttribute()),
    ownKeys: () => Reflect.ownKeys(select(currentAttribute())),
    getOwnPropertyDescriptor: (_target, key) => ({
      value: Reflect.get(select(currentAttribute()), key), enumerable: true, configurable: true, writable: false,
    }),
  });
}

export const tokens = {
  get colors(): ThemeColors { return palette((mode) => tokensJson.themes[mode].colors); },
  get chart(): ChartColors { return palette((mode) => tokensJson.themes[mode].chart); },
};

/** Direct, snapshot palette for code that must capture concrete color strings. */
export function themePalette(mode: ThemeMode = currentAttribute()): { colors: ThemeColors; chart: ChartColors } {
  return tokensJson.themes[mode];
}

/** React hook: re-renders the caller when the theme changes. */
export function useThemeMode(): ThemeMode {
  return useSyncExternalStore(subscribeTheme, getThemeMode, () => DEFAULT_THEME);
}
