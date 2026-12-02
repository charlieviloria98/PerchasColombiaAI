/**
 * Contrato con el backend: las redes y destinos de /api/fuentes deben ser exactamente los
 * `Literal` de backend/app/schemas/fuentes.py. Si no coinciden, el alta falla con 422
 * ("Revisa: red"), como ocurrió en el primer uso real.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { DESTINO_LABELS, FUENTE_RED_LABELS } from './fuentes';

const schema = readFileSync(resolve(__dirname, '../../../backend/app/schemas/fuentes.py'), 'utf8');

function literal(name: string): string[] {
  const m = schema.match(new RegExp('^' + name + ' = Literal\\[([^\\]]*)\\]', 'm'));
  if (!m?.[1]) throw new Error(`No se encontró ${name} en schemas/fuentes.py`);
  return [...m[1].matchAll(/"([^"]+)"/g)].map((x) => x[1] ?? '').sort();
}

describe('contrato de /api/fuentes con el backend', () => {
  it('las redes de origen son las mismas que acepta el backend', () => {
    expect(Object.keys(FUENTE_RED_LABELS).sort()).toEqual(literal('Red'));
  });
  it('las redes de destino son las mismas que acepta el backend', () => {
    expect(Object.keys(DESTINO_LABELS).sort()).toEqual(literal('RedDestino'));
  });
});
