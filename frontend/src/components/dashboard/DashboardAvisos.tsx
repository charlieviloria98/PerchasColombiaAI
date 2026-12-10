import { Link } from 'react-router-dom';
import { OctagonAlert, TriangleAlert } from 'lucide-react';
import { useResource } from '../../api/hooks';
import type { AppNotification } from '../../api/panel';
import type { Page } from '../../api/types';
import { Card } from '../ui/PageParts';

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
    <Card title="Avisos que requieren atención" className="mb-6">
      <ul className="space-y-3">
        {avisos.map((n) => {
          const Icon = n.nivel === 'critica' || n.nivel === 'error' ? OctagonAlert : TriangleAlert;
          return (
            <li key={n.id} className="flex gap-3 rounded-md bg-sem-aviso-bg p-3 text-sem-aviso-fg">
              <Icon aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0" />
              <div>
                <p className="font-semibold">{n.titulo}</p>
                <p className="text-small">{n.mensaje}</p>
              </div>
            </li>
          );
        })}
      </ul>
      <p className="mt-3 flex flex-wrap gap-4 text-small">
        {google ? (
          <Link to="/conexiones" className="font-semibold text-primary underline underline-offset-2">
            Ir a Conexiones
          </Link>
        ) : null}
        <Link to="/notificaciones" className="font-semibold text-primary underline underline-offset-2">
          Ver todas las notificaciones
        </Link>
      </p>
    </Card>
  );
}
