import type { ReactNode } from 'react';
import { cn } from '../../lib/format';

/**
 * Motivos de ilustración. Los cuatro nombres antiguos se conservan (las pantallas los usan) y
 * apuntan a las ilustraciones de REDXORIA (docs/DISENO-REDXORIA.md 5):
 * - `aprobar` (= `bastidor`): pila de 3 tarjetas con un check.
 * - `calendario` (= `carrete`): rejilla de 7×3 puntos con hoy en rojo.
 * - `historial` (= `rollo`): línea de tiempo con 3 nodos.
 * - `drive` (= `aguja`): carpeta con un enchufe cortado («falta conectar»).
 * - `negocios`: tres edificios, el más alto en rojo.
 */
export type EmptyMotif =
  | 'bastidor'
  | 'rollo'
  | 'carrete'
  | 'aguja'
  | 'aprobar'
  | 'calendario'
  | 'historial'
  | 'drive'
  | 'negocios';

type Canonical = 'aprobar' | 'calendario' | 'historial' | 'drive' | 'negocios';
const ALIAS: Record<EmptyMotif, Canonical> = {
  bastidor: 'aprobar',
  rollo: 'historial',
  carrete: 'calendario',
  aguja: 'drive',
  aprobar: 'aprobar',
  calendario: 'calendario',
  historial: 'historial',
  drive: 'drive',
  negocios: 'negocios',
};

/** Ilustraciones 120×96, trazo `currentColor` 1.5 px y un único toque del rojo de marca. */
export function EmptyIllustration({ motif }: { motif: EmptyMotif }) {
  const m = ALIAS[motif];
  const line = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  const card = { fill: 'var(--color-surface)', stroke: 'currentColor', strokeWidth: 1.5, strokeLinejoin: 'round' as const };
  const brand = 'var(--color-brand)';
  return (
    <svg width="120" height="96" viewBox="0 0 120 96" aria-hidden="true" focusable="false" className="text-ink-muted">
      {m === 'aprobar' && (
        <>
          <rect x="30" y="30" width="64" height="44" rx="7" {...card} opacity="0.45" />
          <rect x="26" y="24" width="64" height="44" rx="7" {...card} opacity="0.7" />
          <rect x="22" y="18" width="64" height="44" rx="7" {...card} />
          <path d="M32 31h26M32 39h18" {...line} />
          <circle cx="72" cy="48" r="8" fill={brand} />
          <path d="M68.5 48l2.5 2.5 4.5-5" fill="none" stroke="#fff" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
        </>
      )}
      {m === 'calendario' && (
        <>
          <rect x="16" y="14" width="88" height="68" rx="9" {...card} />
          <path d="M16 30h88" {...line} />
          {Array.from({ length: 21 }, (_, i) => {
            const cx = 27 + (i % 7) * 11;
            const cy = 44 + Math.floor(i / 7) * 13;
            return i === 10 ? (
              <circle key={i} cx={cx} cy={cy} r="4" fill={brand} />
            ) : (
              <circle key={i} cx={cx} cy={cy} r="1.6" fill="currentColor" />
            );
          })}
        </>
      )}
      {m === 'historial' && (
        <>
          <path d="M24 48h72" {...line} strokeDasharray="2 4" />
          <circle cx="28" cy="48" r="6" {...card} />
          <circle cx="60" cy="48" r="6" {...card} />
          <circle cx="92" cy="48" r="6" fill={brand} />
          <path d="M20 68h16M52 68h16M84 68h16" {...line} opacity="0.6" />
          <path d="M22 30h12M54 30h12" {...line} opacity="0.6" />
        </>
      )}
      {m === 'drive' && (
        <>
          <path d="M14 30a6 6 0 0 1 6-6h20l7 7h33a6 6 0 0 1 6 6v33a6 6 0 0 1-6 6H20a6 6 0 0 1-6-6z" {...card} />
          <path d="M86 52h8" {...line} />
          <path d="M94 46v12M100 46v12" {...line} />
          <path d="M108 52h-4" {...line} />
          <rect x="88" y="44" width="16" height="16" rx="3" fill="none" stroke={brand} strokeWidth="1.5" strokeDasharray="3 3" />
        </>
      )}
      {m === 'negocios' && (
        <>
          <path d="M14 80h92" {...line} />
          <rect x="22" y="46" width="22" height="34" rx="3" {...card} />
          <rect x="49" y="18" width="24" height="62" rx="3" fill="none" stroke={brand} strokeWidth="1.5" />
          <rect x="78" y="36" width="20" height="44" rx="3" {...card} />
          <path d="M28 56h10M28 64h10M84 46h8M84 54h8M84 62h8" {...line} opacity="0.6" />
          <path d="M55 28h12M55 36h12M55 44h12M55 52h12" stroke={brand} strokeWidth="1.5" strokeLinecap="round" opacity="0.7" />
        </>
      )}
    </svg>
  );
}

/** «Nada por *aprobar*»: lo que va entre asteriscos sale en cursiva. Sin asteriscos, texto tal cual. */
function SerifTitle({ text }: { text: string }) {
  if (!text.includes('*')) return <>{text}</>;
  return (
    <>
      {text.split(/(\*[^*]+\*)/g).map((part, i) =>
        part.startsWith('*') && part.endsWith('*') ? <em key={i}>{part.slice(1, -1)}</em> : part,
      )}
    </>
  );
}

export interface EmptyStateProps {
  title: string;
  description: string;
  motif?: EmptyMotif;
  action?: ReactNode;
  className?: string;
}

/**
 * Estado vacío (docs/DISENO-REDXORIA.md 6.12): ilustración + titular en serif + una línea de ayuda
 * + una sola acción, sobre una retícula de puntos tenue.
 * Uso: <EmptyState title="Nada por *aprobar*" description="..." action={<Button>...</Button>} />
 */
export function EmptyState({ title, description, motif = 'bastidor', action, className }: EmptyStateProps) {
  return (
    <div className={cn('relative isolate flex flex-col items-center px-4 py-14 text-center', className)}>
      <div aria-hidden="true" className="grid-dots absolute inset-0 -z-10 opacity-70" />
      <EmptyIllustration motif={motif} />
      <h2 className="mt-6 font-serif text-hero-xs font-normal text-ink">
        <SerifTitle text={title} />
      </h2>
      <p className="mt-2 max-w-[52ch] text-base text-ink-2">{description}</p>
      {action ? <div className="mt-6">{action}</div> : null}
    </div>
  );
}
