import { NETWORK_LABELS } from '../../api/types';
import type { NetworkId } from '../../api/types';
import { cn } from '../../lib/format';

/** Color de cada red (tokens `--chart-*`, docs/DISENO-REDXORIA.md 2.4). */
export const NETWORK_COLOR: Record<NetworkId, string> = {
  instagram: 'var(--chart-instagram)',
  facebook: 'var(--chart-facebook)',
  tiktok: 'var(--chart-tiktok)',
  whatsapp: 'var(--chart-whatsapp)',
};

const BG: Record<NetworkId, string> = {
  instagram: 'bg-chart-instagram',
  facebook: 'bg-chart-facebook',
  tiktok: 'bg-chart-tiktok',
  whatsapp: 'bg-chart-whatsapp',
};

/** Inicial de cada red: lucide no trae marcas y no se usan logotipos de terceros. */
const INITIAL: Record<NetworkId, string> = { instagram: 'I', facebook: 'f', tiktok: 'T', whatsapp: 'W' };

/**
 * Insignia circular de la red con su inicial (nunca solo color). Decorativa: el nombre de la red
 * va siempre en el texto vecino; si se usa sola, pase `labelled` para que se lea el nombre.
 */
export function NetworkBadge({ red, size = 20, labelled = false, className }: { red: NetworkId; size?: 16 | 20 | 24 | 28; labelled?: boolean; className?: string }) {
  const text = size <= 16 ? 'text-[9px]' : size === 20 ? 'text-[11px]' : 'text-[13px]';
  return (
    <span
      {...(labelled ? { role: 'img', 'aria-label': NETWORK_LABELS[red] } : { 'aria-hidden': true })}
      style={{ width: size, height: size }}
      className={cn('inline-flex shrink-0 select-none items-center justify-center rounded-full font-bold leading-none text-surface', BG[red], text, className)}
    >
      {INITIAL[red]}
    </span>
  );
}

/** Punto de color de la red, sin texto (para acompañar un nombre ya visible). */
export function NetworkDot({ red, className }: { red: NetworkId; className?: string }) {
  return <span aria-hidden="true" className={cn('inline-block h-2 w-2 shrink-0 rounded-full', BG[red], className)} />;
}
