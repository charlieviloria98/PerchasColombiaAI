import { useState } from 'react';
import { api } from '../../api/client';
import { useResource } from '../../api/hooks';
import { useAction } from '../../api/panel';
import type { MasterDocChanges, MasterDocSectionDiff, MasterDocSource, MasterDocSync } from '../../api/panel';
import { formatDateTime } from '../../lib/format';
import { Button } from '../ui/Button';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { Card, ResourceView } from '../ui/PageParts';
import { EditorsCard } from './EditorsCard';
import { DriveBrowser } from './DriveBrowser';

interface MasterDoc {
  version: string | null;
  estado: 'valido' | 'con_errores' | 'sin_cargar';
  validado_en?: string | null;
  errores?: string[] | null;
}

const ESTADO_TEXT = { valido: 'Correcto', con_errores: 'Con errores', sin_cargar: 'Sin cargar' } as const;
const SYNC_TEXT: Record<MasterDocSync['resultado'], string> = {
  sin_cambios: 'El documento no cambió desde la última lectura.',
  aplicada: 'Se leyó el documento y la nueva versión ya está en uso.',
  pendiente_aprobacion: 'Hay cambios sensibles (precios, promociones, condiciones). Revíselos más abajo y apruebe o rechace.',
  invalida: 'El documento tiene errores y no se aplicó. Corríjalo en Google Docs.',
  rechazada_antes: 'Esa versión ya había sido rechazada por usted. Edite el documento para generar otra.',
};

/** Línea de diff: «+ texto» entra, «- texto» sale. Se muestra con símbolo y texto, no solo con color. */
function DiffSection({ d }: { d: MasterDocSectionDiff }) {
  return (
    <section aria-label={`Cambios en ${d.titulo}`} className="rounded-lg border border-line bg-surface-2 p-3">
      <h4 className="text-base font-semibold text-ink">{d.titulo}</h4>
      {d.diferencias.length > 0 ? (
        <ul className="mt-2 space-y-1 font-mono text-[0.875rem]">
          {d.diferencias.map((l, i) => {
            const removed = l.startsWith('-');
            const added = l.startsWith('+');
            return (
              <li
                key={i}
                className={`rounded-sm px-2 py-1 ${added ? 'bg-sem-exito-bg text-sem-exito-fg' : removed ? 'bg-sem-error-bg text-sem-error-fg' : 'text-ink-2'}`}
              >
                <span className="sr-only">{added ? 'Agregado: ' : removed ? 'Quitado: ' : 'Sin cambio: '}</span>
                {l}
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="mt-2 grid gap-3 md:grid-cols-2">
          <div>
            <p className="text-small font-semibold text-ink-2">Antes</p>
            <ul className="list-disc pl-5 text-small text-ink">{d.antes.length ? d.antes.map((l, i) => <li key={i}>{l}</li>) : <li>Vacío</li>}</ul>
          </div>
          <div>
            <p className="text-small font-semibold text-ink-2">Después</p>
            <ul className="list-disc pl-5 text-small text-ink">{d.despues.length ? d.despues.map((l, i) => <li key={i}>{l}</li>) : <li>Vacío</li>}</ul>
          </div>
        </div>
      )}
    </section>
  );
}

/** Documento maestro: estado, elegir el documento, leerlo ahora y aprobar o rechazar cambios sensibles. */
export function MasterDocPanel() {
  const doc = useResource<MasterDoc>('master-document', '/api/master-document');
  const source = useResource<MasterDocSource>('master-document-source', '/api/master-document/source');
  const changes = useResource<MasterDocChanges>('master-document-changes', '/api/master-document/changes');
  const [choosing, setChoosing] = useState(false);
  const [decision, setDecision] = useState<'approve' | 'reject' | null>(null);
  const [syncNote, setSyncNote] = useState<string>();

  const inv = ['master-document', 'master-document-source', 'master-document-changes', 'priorities'];
  const pick = useAction<string>({
    run: (documento) => api.put('/api/master-document/source', { documento }),
    invalidate: inv,
    okTitle: 'Documento elegido',
    errorTitle: 'No se pudo elegir el documento',
    onDone: () => setChoosing(false),
  });
  const sync = useAction<void, MasterDocSync>({
    run: () => api.post<MasterDocSync>('/api/master-document/sync'),
    invalidate: inv,
    errorTitle: 'No se pudo leer el documento',
    onDone: (r) => setSyncNote(SYNC_TEXT[r.resultado] + (r.errores.length ? ` ${r.errores.join(' ')}` : '')),
  });
  const decide = useAction<{ kind: 'approve' | 'reject'; version: string }>({
    run: ({ kind, version }) => api.post(`/api/master-document/${kind}`, { version }),
    invalidate: inv,
    okTitle: 'Decisión registrada',
    okMessage: 'Quedó anotada en el registro de auditoría.',
    errorTitle: 'No se pudo registrar la decisión',
    onDone: () => setDecision(null),
  });

  const pending = changes.data?.pendiente ?? null;

  return (
    <div className="space-y-6">
      <Card title="Documento maestro">
        <ResourceView
          query={doc}
          endpoint="/api/master-document"
          fallback="cards"
          notConnected={{ title: 'El documento maestro aún no está conectado', description: 'Falta conectar el documento maestro con el programa.' }}
          empty={{ title: 'Sin documento maestro', description: 'Cuando se cargue, aquí verá su versión y si pasó la validación.' }}
        >
          {(d) => (
            <div className="space-y-3">
              <p className="text-base text-ink">
                Documento elegido: <strong>{source.data?.nombre ?? (source.data?.id ? 'sin nombre' : 'ninguno todavía')}</strong>
              </p>
              <p className="text-base text-ink">
                Versión vigente: <strong>{d.version ?? 'ninguna'}</strong>
              </p>
              <p className="text-base text-ink">
                Validación: <strong>{ESTADO_TEXT[d.estado]}</strong>
                {d.validado_en ? ` (${formatDateTime(d.validado_en)})` : ''}
              </p>
              {d.errores && d.errores.length > 0 ? (
                <ul className="list-disc space-y-1 pl-5 text-base text-sem-error-fg">
                  {d.errores.map((e) => (
                    <li key={e}>{e}</li>
                  ))}
                </ul>
              ) : null}
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" onClick={() => setChoosing((v) => !v)}>
                  {choosing ? 'Cerrar el explorador' : source.data?.id ? 'Cambiar documento' : 'Elegir documento maestro'}
                </Button>
                <Button onClick={() => sync.mutate()} disabled={!source.data?.id} loading={sync.isPending} loadingLabel="Leyendo...">
                  Leer el documento ahora
                </Button>
              </div>
              {syncNote ? (
                <p role="status" className="rounded-md bg-sem-info-bg p-3 text-small font-semibold text-sem-info-fg">
                  {syncNote}
                </p>
              ) : null}
              {choosing ? <DriveBrowser mode="documentos" pickLabel="Elegir este documento" busy={pick.isPending} onPick={(f) => pick.mutate(f.id)} /> : null}
            </div>
          )}
        </ResourceView>
      </Card>

      <Card title="Cambios pendientes de aprobación">
        <ResourceView
          query={changes}
          endpoint="/api/master-document/changes"
          fallback="cards"
          notConnected={{ title: 'Los cambios aún no están conectados', description: 'Falta conectar este servicio con el programa.' }}
          empty={{ title: 'Sin información de cambios', description: 'El programa todavía no informó cambios.' }}
        >
          {(c) =>
            c.pendiente ? (
              <div className="space-y-4">
                <p className="text-base text-ink">
                  La versión <strong>{c.pendiente.version}</strong> cambia datos sensibles y no se usará hasta que usted la apruebe
                  {c.pendiente.leida_en ? ` (leída el ${formatDateTime(c.pendiente.leida_en)})` : ''}. La IA sigue usando la versión anterior.
                </p>
                {c.pendiente.cambios.length === 0 ? (
                  <p className="text-small text-ink-2">No hay un detalle de diferencias disponible.</p>
                ) : (
                  <div className="space-y-3">
                    {c.pendiente.cambios.map((d) => (
                      <DiffSection key={d.seccion} d={d} />
                    ))}
                  </div>
                )}
                <div className="flex flex-wrap gap-2">
                  <Button onClick={() => setDecision('approve')}>Aprobar cambios</Button>
                  <Button variant="danger" onClick={() => setDecision('reject')}>
                    Rechazar cambios
                  </Button>
                </div>
              </div>
            ) : (
              <p className="text-base text-ink-2">No hay cambios esperando su aprobación.</p>
            )
          }
        </ResourceView>
        {changes.data?.permisos?.alertas && changes.data.permisos.alertas.length > 0 ? (
          <div className="mt-4 rounded-md bg-sem-aviso-bg p-3 text-small font-semibold text-sem-aviso-fg">
            <p>Avisos sobre quién puede editar el documento:</p>
            <ul className="list-disc pl-5">
              {changes.data.permisos.alertas.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </Card>

      <EditorsCard />

      <ConfirmDialog
        open={decision !== null && pending !== null}
        tone={decision === 'reject' ? 'danger' : 'primary'}
        title={decision === 'reject' ? '¿Rechazar los cambios del documento?' : '¿Aprobar los cambios del documento?'}
        description={
          decision === 'reject'
            ? 'La IA seguirá usando la versión anterior. Para volver a proponer estos cambios habrá que editar el documento.'
            : 'Desde ahora la IA usará los nuevos precios, promociones y condiciones. Confirme que los revisó.'
        }
        confirmLabel={decision === 'reject' ? 'Rechazar cambios' : 'Aprobar cambios'}
        busy={decide.isPending}
        onConfirm={() => pending && decision && decide.mutate({ kind: decision, version: pending.version })}
        onCancel={() => setDecision(null)}
      />
    </div>
  );
}
