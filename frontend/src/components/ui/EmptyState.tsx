import type { ReactNode } from 'react';
import { cn } from '../../lib/format';

export type EmptyMotif = 'bastidor' | 'rollo' | 'carrete' | 'aguja';

/**
 * Ilustraciones (Puntada v2): formas con relleno suave del primario, trazo fino continuo y una
 * sola puntada fucsia (el hilo). Sin animación.
 */
export function EmptyIllustration({ motif }: { motif: EmptyMotif }) {
  const soft = { fill: 'var(--color-primary-soft)', stroke: 'var(--color-primary)', strokeWidth: 1.6, strokeLinejoin: 'round' as const };
  const line = { fill: 'none', stroke: 'var(--color-primary)', strokeWidth: 1.6, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  const paper = { fill: 'var(--color-surface)', stroke: 'var(--color-primary)', strokeWidth: 1.6, strokeLinejoin: 'round' as const };
  const thread = { fill: 'none', stroke: 'var(--color-accent)', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeDasharray: '3 3' };
  const knot = { fill: 'var(--color-accent)' };
  return (
    <svg width="128" height="104" viewBox="0 0 160 130" aria-hidden="true" focusable="false">
      <ellipse cx="80" cy="118" rx="46" ry="5" fill="var(--color-surface-3)" />
      {motif === 'bastidor' && (
        <>
          <circle cx="80" cy="58" r="40" {...soft} />
          <circle cx="80" cy="58" r="31" {...paper} />
          <path d="M70 98h20l-2.5 10h-15z" {...soft} />
          <path d="M66 60c6-10 16-12 22-4s12 6 16-2" {...line} />
          <path d="M104 72c10 8 18 10 28 20" {...thread} />
          <circle cx="133" cy="93" r="2.4" {...knot} />
        </>
      )}
      {motif === 'rollo' && (
        <>
          <rect x="36" y="32" width="88" height="56" rx="10" {...soft} />
          <ellipse cx="36" cy="60" rx="9" ry="28" {...paper} />
          <rect x="60" y="48" width="40" height="24" rx="5" {...paper} />
          <path d="M68 60h24" {...line} />
          <path d="M100 66c12 6 20 16 28 26" {...thread} />
          <circle cx="129" cy="93" r="2.4" {...knot} />
        </>
      )}
      {motif === 'carrete' && (
        <>
          <rect x="54" y="38" width="52" height="54" rx="6" {...soft} />
          <rect x="48" y="28" width="64" height="12" rx="5" {...paper} />
          <rect x="48" y="90" width="64" height="12" rx="5" {...paper} />
          <path d="M62 52h36M62 64h36M62 76h36" {...line} />
          <path d="M106 70c14 4 22 14 28 26" {...thread} />
          <circle cx="135" cy="97" r="2.4" {...knot} />
        </>
      )}
      {motif === 'aguja' && (
        <>
          <circle cx="78" cy="60" r="40" {...soft} />
          <path d="M44 94L110 28" {...line} strokeWidth={2.2} />
          <ellipse cx="113" cy="25" rx="6" ry="3" transform="rotate(-45 113 25)" {...paper} />
          <path d="M114 30c12 14 2 32-20 38s-30 12-26 22" {...thread} />
          <circle cx="68" cy="90" r="2.4" {...knot} />
        </>
      )}
    </svg>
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
 * Estado vacío: ilustración + título + por qué + una acción.
 * Uso: <EmptyState title="Todavía no hay publicaciones" description="..." action={<Button>...</Button>} />
 */
export function EmptyState({ title, description, motif = 'bastidor', action, className }: EmptyStateProps) {
  return (
    <div className={cn('flex flex-col items-center px-4 py-12 text-center', className)}>
      <EmptyIllustration motif={motif} />
      <h2 className="mt-5 text-h3 font-semibold text-ink">{title}</h2>
      <p className="mt-1.5 max-w-[46ch] text-base text-ink-2">{description}</p>
      {action ? <div className="mt-6">{action}</div> : null}
    </div>
  );
}
