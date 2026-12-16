import tokens from './src/styles/tokens.json' with { type: 'json' };

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: { extend: {
    colors: { terminal: tokens.colors, chart: tokens.chart },
    borderRadius: tokens.radius,
    spacing: tokens.spacing,
    fontFamily: tokens.fontFamily,
    backgroundImage: tokens.backgroundImage,
    fontSize: { '2xs': ['11px', '16px'] },
    transitionDuration: { DEFAULT: 'var(--motion-standard)' },
    transitionTimingFunction: { DEFAULT: 'var(--ease-standard)' },
    boxShadow: tokens.boxShadow,
  } },
  plugins: [],
};
