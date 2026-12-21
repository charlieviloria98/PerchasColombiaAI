import { Link } from 'react-router-dom';
import { OctagonAlert, TriangleAlert } from 'lucide-react';
import { useResource } from '../../api/hooks';
import type { AppNotification } from '../../api/panel';
import type { Page } from '../../api/types';

/** Entidades de los avisos que el Dashboard destaca (las crea el backend). */
export const ENTIDAD_GOOGLE = 'google_reauth';
export const ENTIDAD_FRANJA = 'planificador_franja';
const ENTIDADES = new Set([ENTIDAD_GOOGLE, ENTIDAD_FRANJA]);
const MAX_AVISOS = 5;

/**
 * Avisos sin leer que piden una acción del dueño: Google desconectado y franjas sin publicación.
 * Reutiliza GET /api/notifications (solo no leídas); si no hay ninguno, no ocupa espacio.
 */
export function DashboardAvisos() {
  const q = useResource<Page<AppNotification>>(
    'notifications',
    '/api/notifications',
    { solo_no_leidas: true, page_size: 50 },
    { refetchInterval: 60_000 },
  );
  const avisos = (q.data?.items ?? []).filter((n) => n.entidad != null && ENTIDADES.has(n.entidad)).slice(0, MAX_AVISOS);
  if (avisos.length === 0) return null;
  const google = avisos.some((n) => n.entidad === ENTIDAD_GOOGLE);

  return (
    <section
      aria-labelledby="avisos-titulo"
      className="mb-8 rounded-lg border border-[color-mix(in_srgb,var(--sem-aviso-fg)_22%,transparent)] bg-sem-aviso-bg p-4 sm:p-5"
    >
      <h2 id="avisos-titulo" className="eyebrow mb-3 text-sem-aviso-fg">
        Avisos que requieren atención
      </h2>
      <ul className="space-y-3">
        {avisos.map((n) => {
          const Icon = n.nivel === 'critica' || n.nivel === 'error' ? OctagonAlert : TriangleAlert;
          return (
            <li key={n.id} className="flex gap-3">
              <span className="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-surface text-sem-aviso-fg shadow-soft">
                <Icon aria-hidden="true" className="h-[18px] w-[18px]" />
              </span>
              <div className="min-w-0">
                <p className="font-semibold text-ink">{n.titulo}</p>
                <p className="mt-0.5 text-small text-ink-2">{n.mensaje}</p>
              </div>
            </li>
          );
        })}
      </ul>
      <p className="mt-4 flex flex-wrap gap-x-5 gap-y-2 pl-11 text-small">
        {google ? (
          <Link to="/conexiones" className="font-semibold text-brand-fg underline decoration-1 underline-offset-[3px]">
            Ir a Conexiones
          </Link>
        ) : null}
        <Link to="/notificaciones" className="font-semibold text-brand-fg underline decoration-1 underline-offset-[3px]">
          Ver todas las notificaciones
        </Link>
      </p>
    </section>
  );
}
