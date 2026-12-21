import { useEffect, useId, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { isNotConnected } from '../../api/client';
import { useSystemStatus } from '../../api/hooks';
import type { ServiceId, ServiceStatus } from '../../api/types';
import { cn, formatDateTime } from '../../lib/format';
import { HEALTH_STATES, HealthIndicator, SERVICE_ICONS } from '../ui/HealthIndicator';
import { SERVICE_LABELS } from '../../api/types';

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

/** Resumen de una línea para la barra superior: color del peor estado + texto (nunca solo color). */
export function summarizeHealth(services: ServiceStatus[]): { text: string; dot: string } {
  const total = services.length;
  const ok = services.filter((s) => s.estado === 'funcionando').length;
  const has = (e: ServiceStatus['estado']) => services.some((s) => s.estado === e);
  if (total === 0 || has('verificando')) return { text: 'Verificando…', dot: 'bg-sem-info-fg' };
  const dot = has('sin_conexion')
    ? 'bg-sem-error-fg'
    : has('avisos')
      ? 'bg-sem-aviso-fg'
      : ok === total
        ? 'bg-sem-exito-fg'
        : 'bg-ink-muted';
  return { text: `${ok} de ${total} en marcha`, dot };
}

/** Lista completa de salud (Dashboard y panel de la barra superior). */
export function HealthList({ dense = false }: { dense?: boolean } = {}) {
  const { services, note } = useServiceList();
  return (
    <>
      <ul className="divide-y divide-line">
        {services.map((s) =>
          dense ? (
            <HealthRowDense key={s.id} service={s} />
          ) : (
            <HealthIndicator key={s.id} service={s.id} state={s.estado} simulated={s.simulado} detail={serviceDetail(s)} />
          ),
        )}
      </ul>
      {note ? <p className="mt-2 font-mono text-[0.875rem] text-ink-muted">{note}</p> : null}
    </>
  );
}

/**
 * Mini-versión de la barra superior: una píldora con el resumen ("Sistema: 1 de 7 en marcha")
 * que abre un panel con el detalle de cada servicio.
 */
export function SystemHealthMenu() {
  const { services } = useServiceList();
  const summary = summarizeHealth(services);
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
        className="inline-flex min-h-touch items-center gap-2 rounded-full px-3 text-small font-semibold text-ink-2 transition-colors duration-fast hover:bg-surface-3 hover:text-ink"
      >
        <span aria-hidden="true" className={cn('h-2 w-2 shrink-0 rounded-full', summary.dot)} />
        <span className="sr-only">Estado del sistema: {summary.text}</span>
        <span aria-hidden="true" className="hidden whitespace-nowrap xl:inline">
          Sistema: {summary.text}
        </span>
        <ChevronDown
          size={16}
          aria-hidden="true"
          className={cn('transition-transform duration-fast', open && 'rotate-180')}
        />
      </button>
      {open ? (
        <div
          id={panelId}
          role="region"
          aria-label="Estado del sistema"
          className="fade-in absolute right-0 top-full z-50 mt-2 w-[min(92vw,28rem)] rounded-xl border border-line bg-surface p-5 shadow-pop"
        >
          <h2 className="text-h3 font-semibold text-ink">Estado del sistema</h2>
          <p className="mt-0.5 text-small text-ink-2">{summary.text}</p>
          <HealthList />
        </div>
      ) : null}
    </div>
  );
}

/** Fila compacta (columna lateral del Dashboard): icono, nombre y estado en una sola línea. */
function HealthRowDense({ service: s }: { service: ServiceStatus }) {
  const ServiceIcon = SERVICE_ICONS[s.id];
  const { Icon, label, cls } = HEALTH_STATES[s.estado];
  const detail = serviceDetail(s);
  return (
    <li className="flex min-h-touch items-center gap-3 py-1.5" title={detail ?? undefined}>
      <ServiceIcon size={16} aria-hidden="true" className="shrink-0 text-ink-muted" />
      <span className="min-w-0 flex-1 truncate text-small font-medium text-ink">
        {SERVICE_LABELS[s.id]}
        {s.simulado ? <span className="ml-1.5 text-chip font-semibold text-ink-muted">(SIMULADOR)</span> : null}
      </span>
      <span className={cn('inline-flex h-6 shrink-0 items-center gap-1 rounded-full px-2 text-chip font-semibold', cls)}>
        <Icon size={14} aria-hidden="true" className={s.estado === 'verificando' ? 'spin-motion' : undefined} />
        {label}
      </span>
    </li>
  );
}
