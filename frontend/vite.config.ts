import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { createHash } from 'node:crypto';
import { realpathSync } from 'node:fs';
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
    name: 'tradely-launcher-identity',
    configureServer(server) {
      const path = realpathSync(resolve(dirname(fileURLToPath(import.meta.url)), '..')).replaceAll('\\', '/');
      const checkout = createHash('sha256').update(process.platform === 'win32' ? path.toLowerCase() : path).digest('hex');
      server.middlewares.use('/__tradely/launcher', (request, response, next) => {
        if (request.method !== 'GET' || request.url !== '/') return next();
        response.setHeader('Content-Type', 'application/json');
        response.setHeader('Cache-Control', 'no-store');
        response.end(JSON.stringify({ application: 'Tradely Vite', checkout_id: checkout,
          launch_protocol: 3, backend_origin: backendTarget.origin }));
      });
    },
  }],
  server: {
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
      output: {
        manualChunks: {
          charts: ['lightweight-charts'],
          react: ['react', 'react-dom', 'react-router-dom'],
        },
      },
    },
  },
});
