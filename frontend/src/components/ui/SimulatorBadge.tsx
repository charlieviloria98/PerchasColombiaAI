import { FlaskConical } from 'lucide-react';
import { Link } from 'react-router-dom';
import { cn } from '../../lib/format';

/**
 * Chip SIMULADOR a nivel de integración (amarillo reservado en exclusiva a este uso).
 * Puntada v2: versión suave (amarillo claro con borde dorado punteado) para no saturar la
 * pantalla cuando hay muchos; conserva texto, icono y forma. La cinta superior sigue intensa.
 * Uso: <SimulatorBadge /> junto al nombre del servicio, de la red o de la publicación.
 */
export function SimulatorBadge({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        'inline-flex h-6 items-center gap-1 rounded-full border border-dashed border-sim-line bg-sim-soft px-2',
        'text-[0.75rem] font-bold uppercase tracking-[0.06em] text-sim-soft-fg',
        className,
      )}
      title="SIMULADOR: esta red no publica de verdad. Sirve para probar sin riesgo."
    >
      <FlaskConical size={13} aria-hidden="true" />
      SIMULADOR
    </span>
  );
}

/**
 * Cinta fija de 36 px sobre la barra superior. No se puede cerrar.
 * - `simuladas` / `reales` (nombres de redes) vienen de GET /api/real-mode; sin ellas se muestra el texto general.
 * - Amarillo solo para simulador. Si hay redes en real se agrega un indicador aparte (azul, con texto "REAL").
 * - Si todas están en real no hay amarillo: la cinta es azul y dice REAL.
 */
export function SimulatorRibbon({ simuladas, reales = [] }: { simuladas?: string[]; reales?: string[] }) {
  const allReal = (simuladas?.length ?? 1) === 0 && reales.length > 0;
  if (allReal) {
    return (
      <div
        role="region"
        aria-label="Aviso de modo real"
        data-testid="real-ribbon"
        className="sticky top-0 z-50 flex h-9 items-center justify-center gap-3 bg-primary px-3 text-small font-medium text-primary-on"
      >
        <p className="truncate">
          <span className="font-bold uppercase tracking-[0.06em]">REAL</span> en todas las redes: lo que se aprueba sale de verdad.
        </p>
        <Link to="/redes" className="shrink-0 underline underline-offset-2">
          Ver redes
        </Link>
      </div>
    );
  }
  return (
    <div
      role="region"
      aria-label="Aviso de modo simulador"
      data-testid="simulator-ribbon"
      className="stitch-band sticky top-0 z-50 flex h-9 items-center justify-center gap-3 bg-sim-bg px-3 text-small font-medium text-sim-fg"
    >
      <FlaskConical size={15} aria-hidden="true" className="shrink-0" />
      <p className="truncate">
        <span className="font-bold uppercase tracking-[0.06em]">SIMULADOR</span>{' '}
        {simuladas && simuladas.length > 0
          ? `en ${simuladas.join(', ')}: no publican de verdad.`
          : 'activo: las redes no publican de verdad. Nada de lo que ve sale a las redes.'}
      </p>
      {reales.length > 0 ? (
        <span data-testid="real-indicator" className="shrink-0 rounded-full bg-primary px-2.5 py-0.5 text-chip font-bold uppercase text-primary-on">
          REAL: {reales.join(', ')}
        </span>
      ) : null}
      <Link to="/redes" className="shrink-0 font-semibold underline decoration-1 underline-offset-[3px]">
        Ver cuáles
      </Link>
    </div>
  );
}
