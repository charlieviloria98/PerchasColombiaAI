import { createContext, useContext } from 'react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowDownRight, ArrowRight, ArrowUpRight, TriangleAlert } from 'lucide-react';
import { cn } from '../../lib/format';
import { Skeleton } from './Skeleton';
import { Sparkline } from './Sparkline';

export interface KpiCardProps {
  label: string;
  /** `null` = sin datos todavía (se muestra "—" y una explicación). */
  value: string | number | null;
  context?: string;
  trend?: 'sube' | 'baja' | 'igual';
  /** Si se indica, la tarjeta completa es un enlace. */
  href?: string;
  /** Resalta con borde de error + icono (p. ej. fallidas > 0). */
  alert?: boolean;
  loading?: boolean;
  /** Icono decorativo opcional (lucide, aria-hidden), junto a la etiqueta. */
  icon?: ReactNode;
  /** Serie para el minigráfico (solo datos reales; con menos de 2 puntos no se dibuja). */
  spark?: number[];
  /** Prefijo del nombre accesible del minigráfico. */
  sparkLabel?: string;
  /** Color del minigráfico (por omisión, la marca). */
  sparkColor?: string;
  /** Contenido extra bajo la cifra (p. ej. un medidor). */
  children?: ReactNode;
}

const TREND = {
  sube: { Icon: ArrowUpRight, text: 'sube', cls: 'text-sem-exito-fg' },
  baja: { Icon: ArrowDownRight, text: 'baja', cls: 'text-sem-aviso-fg' },
  igual: { Icon: ArrowRight, text: 'sin cambios', cls: 'text-ink-muted' },
} as const;

/** Dentro de una franja las celdas pierden su borde propio: la franja es la única superficie. */
const InStrip = createContext(false);

/**
 * Franja de métricas (docs/DISENO-REDXORIA.md 4 y 6.4): una sola superficie con celdas separadas por
 * divisores de 1 px (no 4 tarjetas con sombra). con 4 celdas, 2×2 en móvil y 4 desde 1024 px; con 3, apiladas en móvil.
 */
export function KpiStrip({ children, label, cols = 4, className }: { children: ReactNode; label: string; cols?: 3 | 4; className?: string }) {
  return (
    <section
      aria-label={label}
      className={cn(
        'grid gap-px overflow-hidden rounded-lg border border-line bg-line shadow-card',
        // Sin huecos grises: con 3 celdas, una columna en móvil; con 4, 2×2 y luego 4.
        cols === 4 ? 'grid-cols-2 lg:grid-cols-4' : 'grid-cols-1 sm:grid-cols-3',
        className,
      )}
    >
      <InStrip.Provider value={true}>{children}</InStrip.Provider>
    </section>
  );
}

/**
 * Métrica: etiqueta → cifra grande en Geist con números tabulares → tendencia con flecha + palabra
 * y minigráfico a la derecha. Funciona sola (tarjeta) o como celda de `KpiStrip`.
 * Uso: <KpiCard label="Publicaciones de hoy" value={3} trend="sube" context="frente a ayer" spark={[1,2,3]} />
 */
export function KpiCard({ label, value, context, trend, href, alert, loading, icon, spark, sparkLabel, sparkColor, children }: KpiCardProps) {
  const inStrip = useContext(InStrip);
  const showSpark = !loading && spark && spark.length > 1;

  const body = (
    <>
      <p className="flex items-center gap-2 text-small font-semibold text-ink-2">
        {alert ? (
          <TriangleAlert size={16} aria-hidden="true" className="shrink-0 text-sem-error-fg" />
        ) : icon ? (
          <span aria-hidden="true" className="inline-flex shrink-0 text-ink-muted [&>svg]:h-4 [&>svg]:w-4">
            {icon}
          </span>
        ) : null}
        <span className="min-w-0">{label}</span>
      </p>
      <div className="mt-3 flex items-end justify-between gap-3">
        {loading ? (
          <Skeleton className="h-10 w-24" />
        ) : (
          <p
            className={cn(
              'num min-w-0 break-words font-display text-display-sm font-semibold text-ink sm:text-display',
              value === null && 'text-ink-muted',
              alert && 'text-sem-error-fg',
            )}
          >
            {value === null ? '—' : value}
          </p>
        )}
        {loading && spark ? <Skeleton className="mb-1 h-8 w-24 max-sm:hidden" /> : null}
        {showSpark ? (
          <Sparkline values={spark} label={sparkLabel ?? `${label}, últimos ${spark.length} días`} color={sparkColor} className="mb-1 max-sm:hidden" />
        ) : null}
      </div>
      {!loading && (context || trend) ? (
        <p className="mt-2 flex items-center gap-1.5 text-small text-ink-2">
          {trend ? (
            <>
              {(() => {
                const { Icon, cls } = TREND[trend];
                return <Icon size={16} aria-hidden="true" className={cn('shrink-0', cls)} />;
              })()}
              <span className="sr-only">{TREND[trend].text}: </span>
            </>
          ) : null}
          <span className="min-w-0">{context}</span>
        </p>
      ) : null}
      {children}
    </>
  );

  const cls = cn(
    'group relative block h-full overflow-hidden',
    inStrip ? 'bg-surface p-4 sm:p-5 lg:p-6' : 'card',
    // Alerta: anillo interior (en la franja no hay borde propio que pintar).
    alert && (inStrip ? 'shadow-[inset_0_0_0_1px_var(--sem-error-fg)] bg-[color-mix(in_srgb,var(--sem-error-bg)_45%,var(--color-surface))]' : 'border-sem-error-fg ring-1 ring-sem-error-fg'),
    href && (inStrip ? 'transition-colors duration-fast ease-out hover:bg-surface-2' : 'card-link'),
  );
  return href ? (
    <Link to={href} className={cls}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}
