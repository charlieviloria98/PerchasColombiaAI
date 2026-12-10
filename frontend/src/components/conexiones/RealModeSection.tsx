import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { REAL_MODE_PATH, realModeApi, summarizeRealMode, useRealMode } from '../../api/realMode';
import { userMessage } from '../../api/client';
import { NETWORKS, NETWORK_LABELS } from '../../api/types';
import type { NetworkId } from '../../api/types';
import { formatDateTime } from '../../lib/format';
import { SimulatorBadge } from '../ui/SimulatorBadge';
import { Button } from '../ui/Button';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { Card, ResourceView } from '../ui/PageParts';
import { useToast } from '../ui/Toast';

/**
 * Publicación real, por red (ADR-024). El panel NO puede activarla: se hace con un script local en
 * este computador. Desde aquí solo se puede volver a simulador (la dirección segura).
 */
export function RealModeSection() {
  const q = useRealMode();
  const qc = useQueryClient();
  const toast = useToast();
  const [target, setTarget] = useState<NetworkId | null>(null);
  const [busy, setBusy] = useState(false);

  const deactivate = async () => {
    if (!target) return;
    setBusy(true);
    try {
      await realModeApi.deactivate(target);
      toast.push({ tone: 'exito', title: 'Volvió a simulador', message: `${NETWORK_LABELS[target]} ya no publica de verdad.` });
      void qc.invalidateQueries({ queryKey: ['real-mode'] });
      void qc.invalidateQueries({ queryKey: ['settings'] });
      setTarget(null);
    } catch (e) {
      toast.push({ tone: 'error', title: 'No se pudo volver a simulador', message: userMessage(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Publicación real">
      <div className="space-y-4">
        <ResourceView
          query={q}
          endpoint={REAL_MODE_PATH}
          fallback="cards"
          notConnected={{ title: 'El estado por red aún no está conectado', description: 'Mientras tanto, todas las redes se tratan como simulador.' }}
          empty={{ title: 'Sin datos', description: 'No se pudo saber el modo de cada red.' }}
          isEmpty={(d) => !summarizeRealMode(d).known}
        >
          {(d) => (
            <ul className="divide-y divide-line rounded-lg border border-line" aria-label="Modo de cada red">
              {NETWORKS.map((n) => {
                const s = d.redes[n];
                const real = s?.activo === true;
                return (
                  <li key={n} className="flex flex-wrap items-center justify-between gap-3 p-3">
                    <div className="space-y-1">
                      <p className="text-base font-semibold text-ink">{NETWORK_LABELS[n]}</p>
                      {real ? (
                        <p className="text-base font-semibold text-primary">
                          Real{s?.activado_en ? <span className="font-normal text-ink-2"> (desde {formatDateTime(s.activado_en)})</span> : null}
                        </p>
                      ) : (
                        <p className="flex items-center gap-2 text-base text-ink-2">
                          <SimulatorBadge /> <span>Simulador</span>
                        </p>
                      )}
                    </div>
                    {real ? (
                      <Button variant="secondary" onClick={() => setTarget(n)}>
                        Volver a simulador<span className="sr-only"> en {NETWORK_LABELS[n]}</span>
                      </Button>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </ResourceView>

        <div className="rounded-md border border-[color-mix(in_srgb,var(--color-primary)_14%,transparent)] bg-primary-soft px-4 py-3 text-small text-ink">
          <p className="font-semibold">Cómo activar la publicación real</p>
          <p className="mt-1">
            Por seguridad, el panel no puede activarla. Hágalo usted mismo en este computador, una red a la vez (se recomienda empezar solo con
            Facebook). Abra PowerShell en la carpeta de Perchas y ejecute:
          </p>
          <pre tabIndex={0} role="region" aria-label="Comando para activar la publicación real" className="mt-2 overflow-x-auto rounded-sm bg-surface p-2 font-mono text-[0.875rem]">
            <code>scripts\Activar-ModoReal.ps1 -Red facebook</code>
          </pre>
          <p className="mt-2">
            Cambie <code className="font-mono">facebook</code> por <code className="font-mono">instagram</code>, <code className="font-mono">whatsapp</code> o{' '}
            <code className="font-mono">tiktok</code> según la red. El script le explica qué significa y le pide escribir una frase de confirmación.
          </p>
          <p className="mt-2 font-semibold">
            Advertencia: en modo real las publicaciones salen a sus redes de verdad y no se pueden deshacer desde Perchas. Cada publicación sigue
            necesitando su aprobación.
          </p>
        </div>
      </div>
      <ConfirmDialog
        open={target !== null}
        tone="danger"
        title={target ? `¿Volver a simulador en ${NETWORK_LABELS[target]}?` : ''}
        description="Dejará de publicar de verdad en esa red. Es seguro: no borra nada de lo ya publicado."
        confirmLabel="Volver a simulador"
        busy={busy}
        onConfirm={() => void deactivate()}
        onCancel={() => setTarget(null)}
      />
    </Card>
  );
}
