import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

export const RESULTADOS =
  process.env.E2E_RESULTS_DIR ??
  path.join(process.env.LOCALAPPDATA ?? os.tmpdir(), 'PerchasColombiaAI-e2e', 'resultados');
export const ARCHIVO_ESTADO = path.join(RESULTADOS, 'estado.json');
export const ARCHIVO_SESION = path.join(RESULTADOS, 'sesion.json');

export interface EstadoServidor {
  port: number;
  pid: number;
  dataDir: string;
  salida: string;
  dist: string;
}

export function leerEstado(): EstadoServidor {
  return JSON.parse(fs.readFileSync(ARCHIVO_ESTADO, 'utf-8')) as EstadoServidor;
}
