import { describe, expect, it } from 'vitest';
import type { HealthState, ServiceStatus } from '../../api/types';
import { summarizeHealth } from './SystemHealth';

const svc = (estado: HealthState): ServiceStatus => ({ id: 'drive', estado, simulado: true });

describe('summarizeHealth', () => {
  it('lista vacía: se muestra como verificando, no como todo en marcha', () => {
    expect(summarizeHealth([])).toEqual({ text: 'Verificando…', dot: 'bg-sem-info-fg' });
  });
  it('alguno verificando gana sobre los demás', () => {
    expect(summarizeHealth([svc('funcionando'), svc('verificando')]).text).toBe('Verificando…');
  });
  it('todos funcionando: verde', () => {
    expect(summarizeHealth([svc('funcionando'), svc('funcionando')])).toEqual({ text: '2 de 2 en marcha', dot: 'bg-sem-exito-fg' });
  });
  it('sin conexión pesa más que avisos', () => {
    expect(summarizeHealth([svc('avisos'), svc('sin_conexion'), svc('funcionando')])).toEqual({
      text: '1 de 3 en marcha',
      dot: 'bg-sem-error-fg',
    });
  });
  it('avisos: ámbar; sin configurar: neutro', () => {
    expect(summarizeHealth([svc('avisos'), svc('funcionando')]).dot).toBe('bg-sem-aviso-fg');
    expect(summarizeHealth([svc('sin_configurar'), svc('funcionando')])).toEqual({ text: '1 de 2 en marcha', dot: 'bg-ink-muted' });
  });
});
