import type { ReactNode } from 'react';
import { cn } from '../../lib/format';

export type EmptyMotif = 'bastidor' | 'rollo' | 'carrete' | 'aguja';

/** Ilustraciones de línea con trazo de puntada y un único toque fucsia (el hilo). Sin animación. */
export function EmptyIllustration({ motif }: { motif: EmptyMotif }) {
  const dash = { fill: 'none', stroke: 'var(--color-border-strong)', strokeWidth: 2, strokeDasharray: '4 3', strokeLinecap: 'round' as const };
  const thread = { fill: 'none', stroke: 'var(--color-accent)', strokeWidth: 2.5, strokeLinecap: 'round' as const };
  return (
    <svg width="160" height="120" viewBox="0 0 160 120" aria-hidden="true" focusable="false">
      {motif === 'bastidor' && (
        <>
          <circle cx="80" cy="56" r="38" {...dash} />
          <circle cx="80" cy="56" r="30" {...dash} />
          <path d="M70 96h20l-3 12H73z" {...dash} />
          <path d="M96 70c10 6 18 4 26 14" {...thread} />
        </>
      )}
      {motif === 'rollo' && (
        <>
          <rect x="34" y="30" width="92" height="56" rx="8" {...dash} />
          <ellipse cx="34" cy="58" rx="8" ry="28" {...dash} />
          <rect x="62" y="48" width="36" height="20" rx="3" {...dash} />
          <path d="M98 58c12 4 20 14 28 22" {...thread} />
        </>
      )}
      {motif === 'carrete' && (
        <>
          <rect x="52" y="24" width="56" height="10" rx="4" {...dash} />
          <rect x="52" y="86" width="56" height="10" rx="4" {...dash} />
          <path d="M60 34v52M100 34v52" {...dash} />
          <path d="M100 70c14 4 22 12 30 24" {...thread} />
        </>
      )}
      {motif === 'aguja' && (
        <>
          <path d="M34 92L112 24" {...dash} />
          <ellipse cx="116" cy="22" rx="6" ry="3" transform="rotate(-42 116 22)" {...dash} />
          <path d="M118 26c14 14 4 34-20 40s-34 12-30 24" {...thread} />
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
    <div className={cn('flex flex-col items-center px-4 py-10 text-center', className)}>
      <EmptyIllustration motif={motif} />
      <h2 className="mt-4 text-h3 font-semibold text-ink">{title}</h2>
      <p className="mt-1 max-w-prose text-base text-ink-2">{description}</p>
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  );
}
