/// <reference types="vitest" />
import { defineConfig } from 'vitest/config';
import type { ProxyOptions } from 'vite';
import react from '@vitejs/plugin-react';

const BACKEND = 'http://127.0.0.1:8765';

// En desarrollo el backend valida Host y Origin de forma exacta: se reescriben
// para que coincidan con los del backend (solo afecta a `npm run dev`).
const proxyTo: ProxyOptions = {
  target: BACKEND,
  changeOrigin: true,
  configure: (proxy) => {
    proxy.on('proxyReq', (proxyReq) => {
      if (proxyReq.getHeader('origin')) proxyReq.setHeader('origin', BACKEND);
      if (proxyReq.getHeader('referer')) proxyReq.setHeader('referer', `${BACKEND}/`);
    });
  },
};

export default defineConfig({
  base: '/',
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    // /login y /auth los sirve el programa (como hace Vercel en producción).
    proxy: { '/api': proxyTo, '/bootstrap': proxyTo, '/login': proxyTo, '/auth': proxyTo },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    // La CSP del backend (default-src 'self') no permite data: URI: nada se incrusta.
    assetsInlineLimit: 0,
  },
  test: {
    environment: 'jsdom',
    globals: false,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    include: ['src/**/*.test.{ts,tsx}'],
  },
});
