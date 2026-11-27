import {
  CalendarClock,
  CircleCheck,
  CircleX,
  Clock,
  ClipboardCheck,
  RefreshCw,
  RotateCcw,
  SkipForward,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import type { PublicationStatus } from '../../api/types';
import { cn } from '../../lib/format';

interface StatusDef {
  Icon: LucideIcon;
  texto: string;
  /** Significado en lenguaje simple (tooltip). */
  significado: string;
  cls: string;
}

/** Record<PublicationStatus, ...>: si falta un estado, no compila. */
const ESTADOS: Record<PublicationStatus, StatusDef> = {
  pendiente: {
    Icon: Clock,
    texto: 'Pendiente',
    significado: 'Está en cola, aún sin hora asignada.',
    cls: 'bg-status-pendiente-bg text-status-pendiente-fg',
  },
  pendiente_aprobacion: {
    Icon: ClipboardCheck,
    texto: 'Por aprobar',
    significado: 'Espera su aprobación: sin ella no se publica.',
    cls: 'bg-status-aprobar-bg text-status-aprobar-fg',
  },
  programado: {
    Icon: CalendarClock,
    texto: 'Programado',
    significado: 'Tiene fecha y hora, saldrá solo.',
    cls: 'bg-status-programado-bg text-status-programado-fg',
  },
  procesando: {
    Icon: RefreshCw,
    texto: 'Procesando',
    significado: 'Se está subiendo ahora mismo.',
    cls: 'bg-status-procesando-bg text-status-procesando-fg',
  },
  publicado: {
    Icon: CircleCheck,
    texto: 'Publicado',
    significado: 'Ya está en la red.',
    cls: 'bg-status-publicado-bg text-status-publicado-fg',
  },
  fallido: {
    Icon: CircleX,
    texto: 'Fallido',
    significado: 'No salió; requiere revisar.',
    cls: 'bg-status-fallido-bg text-status-fallido-fg',
  },
  reprogramado: {
    Icon: RotateCcw,
    texto: 'Reprogramado',
    significado: 'Se movió a otra hora (por ejemplo tras un corte).',
    cls: 'bg-status-reprogramado-bg text-status-reprogramado-fg',
  },
  omitido: {
    Icon: SkipForward,
    texto: 'Omitido',
    significado: 'El sistema decidió no publicar y explica el motivo.',
    cls: 'bg-status-omitido-bg text-status-omitido-fg',
  },
};

export function statusText(status: PublicationStatus): string {
  return ESTADOS[status].texto;
}

/**
 * Estado de publicación: icono + texto + color + forma (Omitido: borde discontinuo).
 * Uso: <StatusChip status="programado" />
 */
export function StatusChip({ status, className }: { status: PublicationStatus; className?: string }) {
  const def = ESTADOS[status];
  const { Icon } = def;
  return (
    <span
      title={def.significado}
      data-status={status}
      className={cn(
        'inline-flex h-7 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 text-chip font-semibold',
        status === 'omitido' ? 'border-[1.5px] border-dashed border-current' : 'border border-[color-mix(in_srgb,currentColor_30%,transparent)]',
        def.cls,
        className,
      )}
    >
      <Icon size={16} aria-hidden="true" className={status === 'procesando' ? 'spin-motion' : undefined} />
      <span>{def.texto}</span>
    </span>
  );
}
