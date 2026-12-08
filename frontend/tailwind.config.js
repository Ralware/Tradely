import tokens from './src/styles/tokens.json' with { type: 'json' };

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: { extend: {
    colors: { terminal: tokens.colors },
    borderRadius: tokens.radius,
    spacing: tokens.spacing,
    fontFamily: tokens.fontFamily,
    fontSize: { '2xs': ['11px', '16px'] },
    transitionDuration: { DEFAULT: 'var(--motion-standard)' },
    transitionTimingFunction: { DEFAULT: 'var(--ease-standard)' },
    boxShadow: Object.fromEntries(['none', 'panel', 'sm', 'DEFAULT', 'md', 'lg', 'xl', '2xl'].map(key => [key, 'none'])),
  } },
  plugins: [],
};
