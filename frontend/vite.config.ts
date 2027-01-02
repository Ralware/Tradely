import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { CalendarDays, Check, ChevronDown, Search } from 'lucide-react';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { createHash } from 'node:crypto';
import { lstatSync, readFileSync, readdirSync, realpathSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const backendTarget = new URL(process.env.VITE_DEV_BACKEND ?? 'http://127.0.0.1:8001');
if (backendTarget.protocol !== 'http:' || !['localhost', '127.0.0.1', '[::1]'].includes(backendTarget.hostname)
    || backendTarget.username || backendTarget.password || backendTarget.pathname !== '/'
    || backendTarget.search || backendTarget.hash) {
  throw new Error('VITE_DEV_BACKEND must be a local HTTP origin');
}

// Forward the browser's Host so FastAPI can validate the original origin.
export default defineConfig({
  plugins: [react(), {
    // Native inputs cannot contain React children. Supply Lucide backgrounds at build time.
    name: 'tradely-form-icons',
    generateBundle() {
      this.emitFile({
        type: 'asset', fileName: 'licenses/lucide-react-LICENSE.txt',
        source: readFileSync(resolve('node_modules/lucide-react/LICENSE'), 'utf8'),
      });
    },
    enforce: 'pre',
    transform(code, id) {
      // Vite serves linked stylesheets with ?direct during development.
      if (!id.split('?')[0].endsWith('/styles/index.css')) return;
      const icons = { calendar: CalendarDays, check: Check, dropdown: ChevronDown, search: Search };
      const variables = Object.entries(icons).map(([name, Icon]) => {
        const svg = renderToStaticMarkup(createElement(Icon, {
          size: 16, strokeWidth: 2.25, color: name === 'check' ? 'white' : '#ddd',
        }));
        return '--glyph-' + name + ':url("data:image/svg+xml,' + encodeURIComponent(svg) + '");';
      });
      return code + '\n:root {' + variables.join('') + '}';
    },
  }, {
    name: 'tradely-public-files',
    buildStart() {
      const allowed = new Set(['manus-routes.json', 'licenses/lightweight-charts-LICENSE.txt',
        'licenses/lightweight-charts-NOTICE.txt']);
      const root = resolve(dirname(fileURLToPath(import.meta.url)), 'public');
      if (lstatSync(root).isSymbolicLink()) this.error('Linked public directory');
      for (const entry of readdirSync(root, { recursive: true, encoding: 'utf8' })) {
        const stat = lstatSync(resolve(root, entry));
        const path = entry.replaceAll('\\', '/');
        if (stat.isSymbolicLink() || !(stat.isDirectory() ? path === 'licenses' : allowed.has(path))) {
          this.error('Unapproved public asset. Keep private data outside frontend/public.');
        }
      }
    },
  }, {
    name: 'tradely-launcher-identity',
    configureServer(server) {
      const path = realpathSync(resolve(dirname(fileURLToPath(import.meta.url)), '..')).replaceAll('\\', '/');
      const checkout = createHash('sha256').update(process.platform === 'win32' ? path.toLowerCase() : path).digest('hex');
      server.middlewares.use('/__tradely/launcher', (request, response, next) => {
        if (request.method !== 'GET' || request.url !== '/') return next();
        response.setHeader('Content-Type', 'application/json');
        response.setHeader('Cache-Control', 'no-store');
        response.end(JSON.stringify({ application: 'Tradely Vite', checkout_id: checkout,
          launch_protocol: 4, backend_origin: backendTarget.origin }));
      });
    },
  }],
  // Recovery copies are whole dependency trees. Scanning their examples
  // and watching thousands of files can stall the local Vite server.
  optimizeDeps: { entries: ['index.html', 'preferences.html'] },
  server: {
    watch: { ignored: ['**/node_modules-backup-*/**', '**/node_modules-recovery-*/**'] },
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    cors: false,
    headers: { 'X-Frame-Options': 'DENY', 'Cross-Origin-Resource-Policy': 'same-origin' },
    proxy: {
      '/api': { target: backendTarget.origin },
    },
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
    strictPort: true,
    cors: false,
    headers: { 'X-Frame-Options': 'DENY', 'Cross-Origin-Resource-Policy': 'same-origin' },
    proxy: {
      '/api': { target: backendTarget.origin },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    rollupOptions: {
      input: { index: resolve('index.html'), preferences: resolve('preferences.html') },
      output: {
        manualChunks: {
          charts: ['lightweight-charts'],
          react: ['react', 'react-dom', 'react-router-dom'],
        },
      },
    },
  },
});
