import tokens from './src/styles/tokens.json' with { type: 'json' };

const kebab = (key) => key.replace(/([a-z0-9])([A-Z])/g, '$1-$2').replace(/[A-Z]/g, (c) => c.toLowerCase());
// Every semantic color resolves through the CSS variables generated in theme.css,
// so both themes share one set of Tailwind class names.
const terminalColors = Object.fromEntries(Object.keys(tokens.themes.dark.colors)
  .map((key) => [key, `rgb(var(--c-${kebab(key)}) / <alpha-value>)`]));
const chartColors = Object.fromEntries(Object.keys(tokens.themes.dark.chart)
  .map((key) => [key, `var(--ch-${kebab(key)})`]));
const { shared } = tokens;

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './preferences.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: { terminal: terminalColors, chart: chartColors },
      borderRadius: shared.radius,
      spacing: shared.spacing,
      fontFamily: shared.fontFamily,
      fontSize: { '2xs': ['11px', '15px'] },
      transitionDuration: { DEFAULT: 'var(--motion-standard)' },
      transitionTimingFunction: { DEFAULT: 'var(--ease-standard)' },
      boxShadow: shared.boxShadow,
    },
  },
  plugins: [],
};
