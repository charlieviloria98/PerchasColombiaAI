import type { ReactNode } from 'react';
import { cn } from '../../lib/format';

/** Esqueleto con la forma del contenido, sin shimmer (DISENO.md 6.12). */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden="true" className={cn('skeleton', className)} />;
}

/** Bloque de carga accesible: anuncia "Cargando" una sola vez. */
export function LoadingBlock({ label = 'Cargando', children }: { label?: string; children: ReactNode }) {
  return (
    <div role="status" aria-live="polite" aria-busy="true">
      <span className="sr-only">{label}...</span>
      {children}
    </div>
  );
}

export function SkeletonRows({ rows = 5 }: { rows?: number }) {
  return (
    <LoadingBlock>
      <div className="divide-y divide-line">
        {Array.from({ length: rows }, (_, i) => (
          <div key={i} className="flex items-center gap-4 px-4 py-4">
            <Skeleton className="h-10 w-10 shrink-0" />
            <Skeleton className="h-4 w-1/3" />
            <Skeleton className="ml-auto h-6 w-24" />
          </div>
        ))}
      </div>
    </LoadingBlock>
  );
}

/** Barra de puntada para procesos largos. */
export function StitchProgress({ label }: { label: string }) {
  return (
    <div role="status" aria-live="polite" className="space-y-2">
      <div className="stitch-progress h-1.5 w-full rounded-full bg-surface-3" aria-hidden="true" />
      <p className="text-small text-ink-2">{label}</p>
    </div>
  );
}
