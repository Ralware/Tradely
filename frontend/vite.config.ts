import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const backendTarget = new URL(process.env.VITE_DEV_BACKEND ?? 'http://127.0.0.1:8001');
if (backendTarget.protocol !== 'http:' || !['localhost', '127.0.0.1', '[::1]'].includes(backendTarget.hostname)
    || backendTarget.username || backendTarget.password || backendTarget.pathname !== '/'
    || backendTarget.search || backendTarget.hash) {
  throw new Error('VITE_DEV_BACKEND must be a local HTTP origin');
}

// Forward the browser's Host so FastAPI can validate the original origin.
export default defineConfig({
  plugins: [react()],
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
