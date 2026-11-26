import { FlaskConical } from 'lucide-react';
import { Link } from 'react-router-dom';
import { cn } from '../../lib/format';

/**
 * Chip SIMULADOR a nivel de integración (amarillo reservado en exclusiva a este uso).
 * Uso: <SimulatorBadge /> junto al nombre del servicio, de la red o de la publicación.
 */
export function SimulatorBadge({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-sm border-b-2 border-dashed border-sim-fg bg-sim-bg px-2 py-0.5',
        'text-chip font-bold uppercase tracking-[0.06em] text-sim-fg',
        className,
      )}
      title="SIMULADOR: esta red no publica de verdad. Sirve para probar sin riesgo."
    >
      <FlaskConical size={16} aria-hidden="true" />
      SIMULADOR
    </span>
  );
}

/**
 * Cinta fija de 36 px sobre la barra superior mientras haya modo simulado.
 * No se puede cerrar.
 */
export function SimulatorRibbon() {
  return (
    <div
      role="region"
      aria-label="Aviso de modo simulador"
      data-testid="simulator-ribbon"
      className="stitch-band sticky top-0 z-50 flex h-9 items-center justify-center gap-3 bg-sim-bg px-3 text-small font-semibold text-sim-fg"
    >
      <FlaskConical size={16} aria-hidden="true" className="shrink-0" />
      <p className="truncate">
        <span className="font-bold uppercase tracking-[0.06em]">SIMULADOR</span> activo: las redes no publican de verdad. Nada
        de lo que ve sale a las redes.
      </p>
      <Link to="/redes" className="shrink-0 underline underline-offset-2">
        Ver cuáles
      </Link>
    </div>
  );
}
