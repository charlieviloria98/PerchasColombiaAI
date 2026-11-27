import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import { ARCHIVO_ESTADO } from './estado';
import type { EstadoServidor } from './estado';

export default async function globalTeardown(): Promise<void> {
  if (!fs.existsSync(ARCHIVO_ESTADO)) return;
  const estado = JSON.parse(fs.readFileSync(ARCHIVO_ESTADO, 'utf-8')) as EstadoServidor;
  try {
    // /T: tambien el proceso hijo del venv.
    execFileSync(`${process.env.SystemRoot ?? 'C:\\Windows'}\\System32\\taskkill.exe`, ['/PID', String(estado.pid), '/T', '/F'], {
      stdio: 'ignore',
    });
  } catch {
    /* ya habia terminado */
  }
  if (!process.env.E2E_KEEP_DATA) {
    await new Promise((r) => setTimeout(r, 800));
    fs.rmSync(estado.dataDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 });
  }
}
