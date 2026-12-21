import type { ReactNode } from 'react';
import { ArrowDown, ArrowUp, ChevronsUpDown } from 'lucide-react';
import { cn } from '../../lib/format';
import { Button } from './Button';
import { SkeletonRows } from './Skeleton';

export interface Column<T> {
  key: string;
  header: string;
  cell: (row: T) => ReactNode;
  align?: 'left' | 'right';
  sortable?: boolean;
  /** Clase extra (p. ej. ancho). */
  className?: string;
}

export interface SortState {
  key: string;
  dir: 'asc' | 'desc';
}

export interface DataTableProps<T> {
  /** Nombre accesible de la tabla. */
  caption: string;
  columns: Column<T>[];
  rows: T[];
  getRowKey: (row: T) => string;
  /** Ficha para móvil (< 768 px). Sin scroll horizontal. */
  renderCard: (row: T) => ReactNode;
  sort?: SortState | null;
  onSortChange?: (next: SortState) => void;
  loading?: boolean;
  /** Se muestra cuando no hay filas y no está cargando. */
  empty?: ReactNode;
  /** "Mostrando 24 de 312 publicaciones" */
  summary?: string;
  page?: number;
  pageSize?: number;
  total?: number;
  onPageChange?: (page: number) => void;
}

/**
 * Tabla del sistema de diseño (docs/DISENO-REDXORIA.md 6.3): cabecera de 36 px en versalitas sobre
 * surface-2, filas de 48 px con divisor de 1 px y hover por capa translúcida, cifras tabulares a la
 * derecha, aria-sort y paginación. En móvil (< 768 px), lista continua de fichas (sin scroll lateral).
 */
export function DataTable<T>({
  caption,
  columns,
  rows,
  getRowKey,
  renderCard,
  sort,
  onSortChange,
  loading,
  empty,
  summary,
  page = 1,
  pageSize = 25,
  total,
  onPageChange,
}: DataTableProps<T>) {
  if (loading) return <SkeletonRows rows={5} />;
  if (rows.length === 0) return <>{empty}</>;

  const toggle = (key: string) => {
    if (!onSortChange) return;
    onSortChange({ key, dir: sort?.key === key && sort.dir === 'asc' ? 'desc' : 'asc' });
  };
  const pages = total !== undefined ? Math.max(1, Math.ceil(total / pageSize)) : 1;

  return (
    <div>
      {summary ? <p className="num mb-3 text-small text-ink-2">{summary}</p> : null}

      <div className="hidden overflow-x-auto rounded-lg border border-line bg-surface shadow-card md:block">
        <table className="w-full border-collapse text-left text-table">
          <caption className="sr-only">{caption}</caption>
          <thead className="border-b border-line bg-surface-2">
            <tr>
              {columns.map((c) => {
                const active = sort?.key === c.key;
                const ariaSort = c.sortable ? (active ? (sort?.dir === 'asc' ? 'ascending' : 'descending') : 'none') : undefined;
                return (
                  <th
                    key={c.key}
                    scope="col"
                    aria-sort={ariaSort}
                    className={cn('h-9 whitespace-nowrap px-4 py-0 text-eyebrow font-semibold uppercase text-ink-muted', c.align === 'right' && 'text-right', c.className)}
                  >
                    {c.sortable ? (
                      <button
                        type="button"
                        onClick={() => toggle(c.key)}
                        className="inline-flex min-h-touch items-center gap-1 rounded-sm font-semibold uppercase transition-colors duration-fast hover:text-ink"
                      >
                        {c.header}
                        {active ? (
                          sort?.dir === 'asc' ? <ArrowUp size={16} aria-hidden="true" /> : <ArrowDown size={16} aria-hidden="true" />
                        ) : (
                          <ChevronsUpDown size={16} aria-hidden="true" />
                        )}
                      </button>
                    ) : (
                      c.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={getRowKey(row)} className="h-12 border-t border-line transition-colors duration-fast first:border-t-0 hover:bg-overlay-hover">
                {columns.map((c) => (
                  <td key={c.key} className={cn('px-4 py-2 align-middle text-ink', c.align === 'right' && 'num text-right font-medium', c.className)}>
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line bg-surface shadow-card md:hidden" aria-label={caption}>
        {rows.map((row) => (
          <li key={getRowKey(row)} className="p-4">
            {renderCard(row)}
          </li>
        ))}
      </ul>

      {onPageChange && total !== undefined && pages > 1 ? (
        <nav aria-label="Paginación" className="mt-4 flex items-center justify-between gap-3">
          <Button variant="secondary" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
            Anterior
          </Button>
          <span className="num text-small text-ink-2">
            Página {page} de {pages}
          </span>
          <Button variant="secondary" disabled={page >= pages} onClick={() => onPageChange(page + 1)}>
            Siguiente
          </Button>
        </nav>
      ) : null}
    </div>
  );
}
