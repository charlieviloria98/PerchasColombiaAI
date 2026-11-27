import os from 'node:os';
import path from 'node:path';
import { defineConfig } from '@playwright/test';

/**
 * Pruebas de navegador (Microsoft Edge ya instalado: NO se descargan navegadores).
 * El backend de prueba (SIMULADOR, datos temporales, puerto libre) lo levanta e2e/global-setup.ts.
 * Resultados y capturas: FUERA del repositorio (por omisión %LOCALAPPDATA%\PerchasColombiaAI-e2e\resultados).
 */
const resultados =
  process.env.E2E_RESULTS_DIR ??
  path.join(process.env.LOCALAPPDATA ?? os.tmpdir(), 'PerchasColombiaAI-e2e', 'resultados');
process.env.E2E_RESULTS_DIR = resultados;
// Puerto libre distinto de 8765 (lo ocupan procesos antiguos). Se fija una sola vez: los workers lo heredan.
if (!process.env.E2E_PORT) process.env.E2E_PORT = String(20000 + Math.floor(Math.random() * 20000));

export default defineConfig({
  testDir: './e2e',
  testMatch: /.*\.spec\.ts/,
  outputDir: path.join(resultados, 'artefactos'),
  globalSetup: './e2e/global-setup.ts',
  globalTeardown: './e2e/global-teardown.ts',
  // Un solo worker: las pruebas funcionales comparten el mismo backend y su estado.
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [['list'], ['json', { outputFile: path.join(resultados, 'resultado.json') }]],
  use: {
    channel: 'msedge',
    headless: true,
    locale: 'es-CO',
    timezoneId: 'America/Bogota',
    reducedMotion: 'reduce',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
});
