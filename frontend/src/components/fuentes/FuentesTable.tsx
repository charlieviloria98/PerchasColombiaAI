import { useState } from 'react';
import { fuentesApi, DESTINO_LABELS, FUENTE_CATEGORIAS, FUENTE_RED_LABELS } from '../../api/fuentes';
import type { Fuente, FuentesConexion, FuentesPresupuesto } from '../../api/fuentes';
import { useAction } from '../../api/panel';
import { formatDateTime } from '../../lib/format';
import { Button } from '../ui/Button';
import { ConfirmDialog } from '../ui/ConfirmDialog';

const ESTADO_TEXTO: Record<Fuente['estado'], string> = { ACTIVA: 'Activa', PAUSADA: 'Pausada', ELIMINADA: 'Quitada' };

function Contador({ n, label }: { n: number; label: string }) {
  return (
    <span className="whitespace-nowrap">
      <strong>{n}</strong> {label}
    </span>
  );
}

/** Lista de fuentes con pausar/reanudar, quitar y «Leer ahora». */
export function FuentesTable({ items, conexion, presupuesto, enCurso }: { items: Fuente[]; conexion: FuentesConexion; presupuesto: FuentesPresupuesto; enCurso: boolean }) {
  const [del, setDel] = useState<Fuente | null>(null);
  const [retirar, setRetirar] = useState(true);
  const estado = useAction<{ id: number; estado: 'ACTIVA' | 'PAUSADA' }>({
    run: (v) => fuentesApi.cambiarEstado(v.id, v.estado),
    invalidate: ['fuentes'],
    okTitle: 'Fuente actualizada',
    errorTitle: 'No se pudo cambiar la fuente',
  });
  const quitar = useAction<{ id: number; retirar: boolean }>({
    run: (v) => fuentesApi.quitar(v.id, v.retirar),
    invalidate: ['fuentes', 'approvals'],
    okTitle: 'Fuente quitada',
    errorTitle: 'No se pudo quitar la fuente',
    onDone: () => setDel(null),
  });
  const leer = useAction<number>({
    run: (id) => fuentesApi.leerAhora(id),
    invalidate: ['fuentes'],
    okTitle: 'Lectura en marcha',
    okMessage: 'Las piezas nuevas aparecerán en «Por aprobar».',
    errorTitle: 'No se pudo leer ahora',
  });

  const leerBloqueo: string | null = presupuesto.pausado
    ? 'el presupuesto del mes está en pausa.'
    : conexion.estado !== 'OK'
      ? 'la conexión de lectura no está lista.'
      : enCurso
        ? 'ya hay una lectura en curso.'
        : null;

  return (
    <>
      <ul aria-label="Fuentes registradas" className="divide-y divide-line">
        {items.map((f) => {
          const nombre = `${FUENTE_RED_LABELS[f.red]} ${f.cuenta}`;
          const c = f.contadores;
          const lecturaOff = f.estado !== 'ACTIVA' || leerBloqueo !== null;
          const hintId = `leer-hint-${f.id}`;
          return (
            <li key={f.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
              <div className="min-w-0 space-y-1">
                <p className="text-base font-semibold text-ink">
                  {nombre}
                  <span className="ml-2 rounded-full border border-line-strong px-2 text-chip font-semibold text-ink-2">{ESTADO_TEXTO[f.estado]}</span>
                </p>
                <p className="text-small text-ink-2">
                  Permiso de {f.permiso_otorgado_por} · {FUENTE_CATEGORIAS[f.categoria] ?? f.categoria} · publica en{' '}
                  {f.redes_destino.map((r) => DESTINO_LABELS[r as keyof typeof DESTINO_LABELS] ?? r).join(', ') || 'ninguna red'}
                </p>
                <p className="flex flex-wrap gap-x-4 text-small text-ink">
                  <Contador n={c.descargadas} label="descargadas" />
                  <Contador n={c.pendientes_aprobacion} label="por aprobar" />
                  <Contador n={c.publicadas} label="publicadas" />
                  <Contador n={c.descartadas} label="descartadas" />
                </p>
                <p className="text-small text-ink-2">
                  Última lectura: {f.ultima_lectura_en ? formatDateTime(f.ultima_lectura_en) : 'todavía ninguna'}
                  {f.motivo_pausa ? ` · Motivo de la pausa: ${f.motivo_pausa}` : ''}
                  {f.ultimo_error ? ` · Último problema: ${f.ultimo_error}` : ''}
                </p>
                {leerBloqueo && f.estado === 'ACTIVA' ? (
                  <p id={hintId} className="text-small text-ink-2">
                    «Leer ahora» no está disponible: {leerBloqueo}
                  </p>
                ) : null}
              </div>
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="secondary"
                  className="px-3 text-small"
                  disabled={lecturaOff}
                  aria-describedby={leerBloqueo && f.estado === 'ACTIVA' ? hintId : undefined}
                  loading={leer.isPending && leer.variables === f.id}
                  loadingLabel="Leyendo..."
                  onClick={() => leer.mutate(f.id)}
                >
                  Leer ahora<span className="sr-only"> {nombre}</span>
                </Button>
                <Button
                  variant="secondary"
                  className="px-3 text-small"
                  disabled={estado.isPending}
                  onClick={() => estado.mutate({ id: f.id, estado: f.estado === 'ACTIVA' ? 'PAUSADA' : 'ACTIVA' })}
                >
                  {f.estado === 'ACTIVA' ? 'Pausar' : 'Reanudar'}
                  <span className="sr-only"> {nombre}</span>
                </Button>
                <Button
                  variant="danger"
                  className="px-3 text-small"
                  onClick={() => {
                    setRetirar(true);
                    setDel(f);
                  }}
                >
                  Quitar<span className="sr-only"> {nombre}</span>
                </Button>
              </div>
            </li>
          );
        })}
      </ul>

      <ConfirmDialog
        open={del !== null}
        title="¿Quitar esta fuente?"
        description={
          <>
            <span>{del ? `Perchas dejará de leer ${FUENTE_RED_LABELS[del.red]} ${del.cuenta}.` : ''}</span>
            <label className="mt-3 flex items-start gap-2 text-base text-ink">
              <input type="checkbox" className="mt-1 h-5 w-5 shrink-0" checked={retirar} onChange={(e) => setRetirar(e.target.checked)} />
              <span>Retirar también las piezas de esta fuente que esperan aprobación</span>
            </label>
          </>
        }
        keeps="Lo ya publicado no se toca."
        confirmLabel="Quitar fuente"
        busy={quitar.isPending}
        onConfirm={() => del && quitar.mutate({ id: del.id, retirar })}
        onCancel={() => setDel(null)}
      />
    </>
  );
}
