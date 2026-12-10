import { describe, expect, it } from 'vitest';
import { shortDay } from './Charts';

describe('shortDay', () => {
  it('convierte una fecha AAAA-MM-DD en día corto y número', () => {
    expect(shortDay('2026-12-04')).toBe('vie 4');
    expect(shortDay('2026-12-07')).toBe('lun 7');
  });
  it('deja igual lo que no es una fecha', () => {
    expect(shortDay('Semana 2')).toBe('Semana 2');
    expect(shortDay('2026-12-04T10:00:00')).toBe('2026-12-04T10:00:00');
  });
  it('vacío o nulo da texto vacío', () => {
    expect(shortDay(undefined)).toBe('');
    expect(shortDay(null)).toBe('');
  });
});
