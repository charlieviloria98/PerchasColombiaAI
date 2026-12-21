import type { ReactNode } from 'react';
import { cn } from '../../lib/format';

/**
 * Esqueleto con la forma del contenido (docs/DISENO-REDXORIA.md 6.8): bloque surface-3 con un
 * destello que se desplaza; con «reducir movimiento» queda estático.
 */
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

/** Tabla en carga: filas de 40 px dentro de una única superficie. */
export function SkeletonRows({ rows = 5 }: { rows?: number }) {
  return (
    <LoadingBlock>
      <div className="overflow-hidden rounded-lg border border-line bg-surface">
        <div className="flex h-9 items-center gap-4 border-b border-line bg-surface-2 px-4">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="ml-auto h-3 w-16" />
        </div>
        <div className="divide-y divide-line">
          {Array.from({ length: rows }, (_, i) => (
            <div key={i} className="flex h-12 items-center gap-4 px-4">
              <Skeleton className="h-7 w-7 shrink-0 rounded-md" />
              <Skeleton className={cn('h-3.5', i % 2 === 0 ? 'w-1/3' : 'w-1/4')} />
              <Skeleton className="ml-auto h-6 w-20 rounded-full" />
            </div>
          ))}
        </div>
      </div>
    </LoadingBlock>
  );
}

/** Franja de 4 métricas en carga (cifra 96×40 y minigráfico 96×32). */
export function SkeletonKpis() {
  return (
    <div aria-hidden="true" className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line lg:grid-cols-4">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="space-y-3 bg-surface p-5">
          <Skeleton className="h-3.5 w-24" />
          <Skeleton className="h-10 w-24" />
          <div className="flex items-end justify-between gap-2">
            <Skeleton className="h-3 w-14" />
            <Skeleton className="h-8 w-24" />
          </div>
        </div>
      ))}
    </div>
  );
}

/** Contenido mientras se confirma la sesión: encabezado + métricas + tabla, sin datos. */
export function SessionLoading() {
  return (
    <LoadingBlock label="Abriendo REDXORIA">
      <div className="mb-8 space-y-3">
        <Skeleton className="h-3 w-20" />
        <Skeleton className="h-8 w-64 max-w-full" />
        <Skeleton className="h-4 w-96 max-w-full" />
      </div>
      <SkeletonKpis />
      <div className="mt-6">
        <div className="overflow-hidden rounded-lg border border-line bg-surface">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="flex h-12 items-center gap-4 border-b border-line px-4 last:border-b-0">
              <Skeleton className="h-3.5 w-1/3" />
              <Skeleton className="ml-auto h-6 w-20 rounded-full" />
            </div>
          ))}
        </div>
      </div>
    </LoadingBlock>
  );
}

/** Barra de progreso indeterminada para procesos largos. */
export function StitchProgress({ label }: { label: string }) {
  return (
    <div role="status" aria-live="polite" className="space-y-2">
      <div className="stitch-progress h-1.5 w-full overflow-hidden rounded-full bg-surface-3" aria-hidden="true" />
      <p className="text-small text-ink-2">{label}</p>
    </div>
  );
}
