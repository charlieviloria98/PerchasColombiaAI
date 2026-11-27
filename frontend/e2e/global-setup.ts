import { execFileSync, spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { ARCHIVO_ESTADO, ARCHIVO_SESION, RESULTADOS } from './estado';
import type { EstadoServidor } from './estado';

const FRONTEND = path.resolve(import.meta.dirname, '..');
const RAIZ = path.resolve(FRONTEND, '..');
const BACKEND = path.join(RAIZ, 'backend');
const PYTHON = path.join(BACKEND, '.venv', 'Scripts', 'python.exe');

const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function puertoLibre(port: number): Promise<boolean> {
  try {
    await fetch(`http://127.0.0.1:${port}/api/health`, { signal: AbortSignal.timeout(1000) });
    return false; // alguien responde
  } catch {
    return true;
  }
}

/** Compila el frontend en una carpeta propia (no toca frontend/dist). */
function compilar(dist: string): void {
  console.log('[e2e] compilando el frontend ->', dist);
  const vite = path.join(FRONTEND, 'node_modules', 'vite', 'bin', 'vite.js');
  execFileSync(process.execPath, [vite, 'build', '--outDir', dist, '--emptyOutDir'], {
    cwd: FRONTEND,
    stdio: 'inherit',
  });
}

export default async function globalSetup(): Promise<void> {
  const port = Number(process.env.E2E_PORT);
  if (!port || port === 8765) throw new Error('E2E_PORT invalido (no se usa 8765).');
  if (!(await puertoLibre(port))) throw new Error(`El puerto ${port} esta ocupado. Reintente.`);
  if (!fs.existsSync(PYTHON)) throw new Error('Falta backend\\.venv. Ejecute scripts\\install.ps1.');

  fs.mkdirSync(RESULTADOS, { recursive: true });
  for (const sub of ['capturas', 'axe', 'hallazgos']) {
    fs.rmSync(path.join(RESULTADOS, sub), { recursive: true, force: true });
    fs.mkdirSync(path.join(RESULTADOS, sub), { recursive: true });
  }

  const dist = process.env.E2E_DIST ?? path.join(RESULTADOS, 'dist');
  if (!process.env.E2E_DIST) compilar(dist);

  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'perchas-e2e-datos-'));
  const salida = path.join(dataDir, 'backend.salida.log');
  const out = fs.openSync(salida, 'a');
  const hijo = spawn(PYTHON, ['-u', path.join(import.meta.dirname, 'servidor_prueba.py'), dist], {
    cwd: BACKEND,
    env: {
      ...process.env,
      PYTHONPATH: BACKEND,
      PERCHAS_PORT: String(port),
      PERCHAS_DATA_DIR: dataDir,
      PERCHAS_PANEL_DIR: dist, // lo usa el backend cuando sirve el panel (E2E_PANEL=backend)
      PYTHONIOENCODING: 'utf-8',
    },
    stdio: ['ignore', out, out],
    windowsHide: true,
  });
  if (!hijo.pid) throw new Error('No se pudo iniciar el backend de prueba.');
  const estado: EstadoServidor = { port, pid: hijo.pid, dataDir, salida, dist };
  fs.writeFileSync(ARCHIVO_ESTADO, JSON.stringify(estado));

  // Igual que el lanzador: esperar el archivo del token y la salud, LEER el token y BORRAR el archivo.
  const archivoToken = path.join(dataDir, 'run', 'bootstrap.token');
  let listo = false;
  for (let i = 0; i < 120 && !listo; i++) {
    if (hijo.exitCode !== null) throw new Error(`El backend se detuvo:\n${fs.readFileSync(salida, 'utf-8')}`);
    if (fs.existsSync(archivoToken)) {
      try {
        listo = (await fetch(`http://127.0.0.1:${port}/api/health`)).status === 200;
      } catch {
        /* aun no */
      }
    }
    if (!listo) await esperar(500);
  }
  if (!listo) throw new Error('El backend de prueba no respondio a tiempo.');
  const token = fs.readFileSync(archivoToken, 'utf-8').trim();
  fs.rmSync(archivoToken, { force: true });
  if (!/^[A-Za-z0-9_-]{20,}$/.test(token)) throw new Error('Token de arranque con formato inesperado.');

  // Canje del token por la cookie de sesion (como /bootstrap?t=... en el navegador del lanzador).
  const r = await fetch(`http://127.0.0.1:${port}/bootstrap?t=${token}`, { redirect: 'manual' });
  if (r.status !== 303) throw new Error(`El canje del token fallo (HTTP ${r.status}).`);
  const cookie = r.headers.getSetCookie().find((c) => c.startsWith('perchas_session='));
  if (!cookie) throw new Error('El backend no entrego la cookie de sesion.');
  const valor = cookie.split(';')[0]!.split('=')[1]!;
  fs.writeFileSync(
    ARCHIVO_SESION,
    JSON.stringify({
      cookies: [
        { name: 'perchas_session', value: valor, domain: '127.0.0.1', path: '/', expires: -1, httpOnly: true, secure: false, sameSite: 'Strict' },
      ],
      origins: [],
    }),
  );
  console.log(`[e2e] backend SIMULADOR listo en el puerto ${port} (datos: ${dataDir})`);
}
