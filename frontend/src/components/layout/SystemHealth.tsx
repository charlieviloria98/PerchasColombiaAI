import { useEffect, useId, useRef, useState } from 'react';
import { Activity } from 'lucide-react';
import { isNotConnected } from '../../api/client';
import { useSystemStatus } from '../../api/hooks';
import type { ServiceId, ServiceStatus } from '../../api/types';
import { formatDateTime } from '../../lib/format';
import { HealthIndicator } from '../ui/HealthIndicator';

export const SERVICE_ORDER: ServiceId[] = ['drive', 'claude', 'facebook', 'instagram', 'tiktok', 'whatsapp', 'motor'];

/** Estado por servicio a partir de la consulta; nunca inventa "funcionando". */
export function useServiceList(): { services: ServiceStatus[]; note?: string } {
  const q = useSystemStatus();
  if (q.isLoading) {
    return { services: SERVICE_ORDER.map((id) => ({ id, estado: 'verificando', simulado: false })) };
  }
  if (q.isError) {
    const notConnected = isNotConnected(q.error);
    return {
      services: SERVICE_ORDER.map((id) => ({
        id,
        estado: notConnected ? 'sin_configurar' : 'sin_conexion',
        simulado: false,
        detalle: notConnected
          ? 'El programa todavía no informa el estado de este servicio.'
          : 'No se pudo consultar el estado.',
      })),
      note: notConnected ? 'Servicio esperado: GET /api/system/status' : undefined,
    };
  }
  const byId = new Map((q.data?.servicios ?? []).map((s) => [s.id, s] as const));
  return {
    services: SERVICE_ORDER.map(
      (id) => byId.get(id) ?? { id, estado: 'sin_configurar', simulado: false, detalle: 'Sin información.' },
    ),
  };
}

export function serviceDetail(s: ServiceStatus): string | null {
  if (s.id === 'drive' && s.ultima_sincronizacion) return `Última sincronización: ${formatDateTime(s.ultima_sincronizacion)}`;
  return s.detalle ?? null;
}

/** Lista completa de salud (Dashboard y panel de la barra superior). */
export function HealthList() {
  const { services, note } = useServiceList();
  return (
    <>
      <ul className="divide-y divide-line">
        {services.map((s) => (
          <HealthIndicator key={s.id} service={s.id} state={s.estado} simulated={s.simulado} detail={serviceDetail(s)} />
        ))}
      </ul>
      {note ? <p className="mt-2 font-mono text-[0.875rem] text-ink-muted">{note}</p> : null}
    </>
  );
}

/**
 * Mini-versión de la barra superior: iconos compactos (servicio + estado) que abren un panel con el detalle.
 */
export function SystemHealthMenu() {
  const { services } = useServiceList();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((v) => !v)}
        className="inline-flex min-h-touch items-center gap-1.5 rounded-md px-2 hover:bg-surface-3"
      >
        <Activity size={20} aria-hidden="true" className="xl:hidden" />
        <span className="sr-only xl:hidden">Estado del sistema</span>
        <span className="hidden items-center gap-1 xl:flex">
          {services.map((s) => (
            <HealthIndicator key={s.id} compact service={s.id} state={s.estado} simulated={s.simulado} />
          ))}
        </span>
      </button>
      {open ? (
        <div
          id={panelId}
          role="region"
          aria-label="Estado del sistema"
          className="absolute right-0 top-full z-50 mt-2 w-[min(92vw,26rem)] rounded-lg border border-line bg-surface p-4 shadow-pop"
        >
          <h2 className="text-h3 font-semibold text-ink">Estado del sistema</h2>
          <HealthList />
        </div>
      ) : null}
    </div>
  );
}
