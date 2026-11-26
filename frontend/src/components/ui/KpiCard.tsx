import { Link } from 'react-router-dom';
import { ArrowDownRight, ArrowRight, ArrowUpRight, TriangleAlert } from 'lucide-react';
import { cn } from '../../lib/format';
import { Skeleton } from './Skeleton';

export interface KpiCardProps {
  label: string;
  /** `null` = sin datos todavía (se muestra "—" y una explicación). */
  value: string | number | null;
  context?: string;
  trend?: 'sube' | 'baja' | 'igual';
  /** Si se indica, la tarjeta completa es un enlace. */
  href?: string;
  /** Resalta con borde de error de 2 px + icono (p. ej. fallidas > 0). */
  alert?: boolean;
  loading?: boolean;
}

const TREND = {
  sube: { Icon: ArrowUpRight, text: 'sube' },
  baja: { Icon: ArrowDownRight, text: 'baja' },
  igual: { Icon: ArrowRight, text: 'sin cambios' },
} as const;

/**
 * Tarjeta KPI: etiqueta, cifra Display (Fraunces) y contexto con icono + palabra.
 * Uso: <KpiCard label="Publicaciones de hoy" value={3} context="frente a ayer: sube" trend="sube" />
 */
export function KpiCard({ label, value, context, trend, href, alert, loading }: KpiCardProps) {
  const body = (
    <>
      <p className="flex items-center gap-2 text-small text-ink-2">
        {alert ? <TriangleAlert size={16} aria-hidden="true" className="text-sem-error-fg" /> : null}
        {label}
      </p>
      {loading ? (
        <Skeleton className="mt-2 h-10 w-24" />
      ) : (
        <p className="num mt-1 font-display text-display-sm font-semibold text-ink sm:text-display">
          {value === null ? '—' : value}
        </p>
      )}
      {!loading && (context || trend) ? (
        <p className="mt-1 flex items-center gap-1 text-small text-ink-2">
          {trend ? (
            <>
              {(() => {
                const { Icon } = TREND[trend];
                return <Icon size={16} aria-hidden="true" />;
              })()}
              <span className="sr-only">{TREND[trend].text}: </span>
            </>
          ) : null}
          {context}
        </p>
      ) : null}
    </>
  );

  const cls = cn('card block', alert && 'border-2 border-sem-error-fg', href && 'hover:bg-surface-2');
  return href ? (
    <Link to={href} className={cls}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}
