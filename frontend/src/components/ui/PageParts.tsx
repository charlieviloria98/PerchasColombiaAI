import { useEffect } from 'react';
import type { ReactNode } from 'react';
import type { UseQueryResult } from '@tanstack/react-query';
import { ApiError, isNotConnected } from '../../api/client';
import { cn } from '../../lib/format';
import { EmptyState } from './EmptyState';
import type { EmptyMotif } from './EmptyState';
import { ErrorState, ServerOfflineBanner } from './ErrorState';
import { LoadingBlock, Skeleton, SkeletonRows } from './Skeleton';

/** Encabezado de pantalla (H1 en Fraunces) con descripción y acciones. También fija el título del documento. */
export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  useEffect(() => {
    document.title = `${title} · Perchas Colombia AI`;
  }, [title]);
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <h1 className="font-display text-h1-sm font-semibold text-ink sm:text-h1">{title}</h1>
        {description ? <p className="mt-1 max-w-prose text-base text-ink-2">{description}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
    </div>
  );
}

export function Card({
  title,
  children,
  className,
  as: Tag = 'section',
}: {
  title?: string;
  children: ReactNode;
  className?: string;
  as?: 'section' | 'div';
}) {
  return (
    <Tag className={cn('card', className)}>
      {title ? <h2 className="mb-3 text-h2 font-semibold text-ink">{title}</h2> : null}
      {children}
    </Tag>
  );
}

/** Barra de filtros sobre la tabla (sin tarjeta aparte). */
export function FilterBar({ children, onClear, label = 'Filtros' }: { children: ReactNode; onClear?: () => void; label?: string }) {
  return (
    <form
      role="search"
      aria-label={label}
      onSubmit={(e) => e.preventDefault()}
      className="mb-4 flex flex-wrap items-end gap-3"
    >
      {children}
      {onClear ? (
        <button
          type="button"
          onClick={onClear}
          className="min-h-touch rounded-md px-3 text-base font-semibold text-primary hover:underline"
        >
          Limpiar filtros
        </button>
      ) : null}
    </form>
  );
}

export interface ResourceViewProps<T> {
  query: UseQueryResult<T, Error>;
  /** Servicio que el backend debe ofrecer (se muestra si aún no existe). */
  endpoint: string;
  /** Título/descripción del estado "falta conectar". */
  notConnected: { title: string; description: string; motif?: EmptyMotif };
  /** Estado vacío cuando el servicio responde sin datos. */
  empty: { title: string; description: string; motif?: EmptyMotif; action?: ReactNode };
  isEmpty?: (data: T) => boolean;
  fallback?: 'rows' | 'cards';
  children: (data: T) => ReactNode;
}

/**
 * Resuelve los cuatro estados de una pantalla: cargando, error, "falta conectar" (404) y vacío.
 * Nunca inventa datos.
 */
export function ResourceView<T>({
  query,
  endpoint,
  notConnected,
  empty,
  isEmpty,
  fallback = 'rows',
  children,
}: ResourceViewProps<T>) {
  if (query.isLoading) {
    return fallback === 'rows' ? (
      <SkeletonRows rows={5} />
    ) : (
      <LoadingBlock>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-36" />
          ))}
        </div>
      </LoadingBlock>
    );
  }
  if (query.isError) {
    if (isNotConnected(query.error)) {
      return (
        <EmptyState
          motif={notConnected.motif ?? 'aguja'}
          title={notConnected.title}
          description={notConnected.description}
          action={<p className="font-mono text-[0.875rem] text-ink-muted">Servicio esperado: {endpoint}</p>}
        />
      );
    }
    return (
      <>
        {query.error instanceof ApiError && query.error.status === 0 ? <ServerOfflineBanner /> : null}
        <ErrorState error={query.error} onRetry={() => void query.refetch()} retrying={query.isFetching} />
      </>
    );
  }
  const data = query.data as T;
  if (data === undefined || data === null || (isEmpty && isEmpty(data))) {
    return <EmptyState {...empty} />;
  }
  return <>{children(data)}</>;
}
