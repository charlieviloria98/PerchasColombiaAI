import {
  CircleCheck,
  CircleDashed,
  Cog,
  Facebook,
  HardDrive,
  Instagram,
  MessageCircle,
  Music2,
  RefreshCw,
  Sparkles,
  TriangleAlert,
  Unplug,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { SERVICE_LABELS } from '../../api/types';
import type { HealthState, ServiceId } from '../../api/types';
import { cn } from '../../lib/format';
import { SimulatorBadge } from './SimulatorBadge';

export const SERVICE_ICONS: Record<ServiceId, LucideIcon> = {
  drive: HardDrive,
  claude: Sparkles,
  facebook: Facebook,
  instagram: Instagram,
  tiktok: Music2,
  whatsapp: MessageCircle,
  motor: Cog,
};

export const HEALTH_STATES: Record<HealthState, { Icon: LucideIcon; label: string; cls: string }> = {
  funcionando: { Icon: CircleCheck, label: 'Funcionando', cls: 'bg-sem-exito-bg text-sem-exito-fg' },
  avisos: { Icon: TriangleAlert, label: 'Con avisos', cls: 'bg-sem-aviso-bg text-sem-aviso-fg' },
  sin_conexion: { Icon: Unplug, label: 'Sin conexión', cls: 'bg-sem-error-bg text-sem-error-fg' },
  sin_configurar: { Icon: CircleDashed, label: 'Sin configurar', cls: 'bg-status-pendiente-bg text-status-pendiente-fg' },
  verificando: { Icon: RefreshCw, label: 'Verificando', cls: 'bg-sem-info-bg text-sem-info-fg' },
};

export interface HealthIndicatorProps {
  service: ServiceId;
  state: HealthState;
  simulated?: boolean;
  detail?: string | null;
  /** Compacto: solo icono del servicio + icono del estado (barra superior). */
  compact?: boolean;
}

/**
 * Indicador de salud: estado en palabra + icono + color, nunca solo color.
 * Uso: <HealthIndicator service="drive" state="funcionando" detail="Última sincronización: hace 12 min" />
 */
export function HealthIndicator({ service, state, simulated, detail, compact }: HealthIndicatorProps) {
  const ServiceIcon = SERVICE_ICONS[service];
  const { Icon, label, cls } = HEALTH_STATES[state];
  const name = SERVICE_LABELS[service];
  const full = `${name}: ${label}${simulated ? ' (SIMULADOR)' : ''}`;

  if (compact) {
    return (
      <span
        role="img"
        aria-label={full}
        title={full}
        className={cn('relative inline-flex h-8 w-8 items-center justify-center rounded-md', cls)}
      >
        <ServiceIcon size={16} aria-hidden="true" />
        <Icon
          size={12}
          aria-hidden="true"
          className={cn('absolute -bottom-1 -right-1 rounded-full bg-surface', state === 'verificando' && 'spin-motion')}
        />
      </span>
    );
  }

  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-3 first:pt-1 last:pb-1">
      <span aria-hidden="true" className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-surface-2 text-ink-2 ring-1 ring-line">
        <ServiceIcon size={17} />
      </span>
      <span className="min-w-[8.5rem] flex-1 text-base font-medium text-ink sm:min-w-[10.5rem] sm:flex-none">{name}</span>
      {simulated ? <SimulatorBadge /> : null}
      <span className={cn('inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-chip font-semibold', cls)}>
        <Icon size={16} aria-hidden="true" className={state === 'verificando' ? 'spin-motion' : undefined} />
        {label}
      </span>
      {detail ? <span className="text-small text-ink-2">{detail}</span> : null}
    </li>
  );
}
