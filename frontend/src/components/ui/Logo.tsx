import { cn } from '../../lib/format';

/**
 * Logo (DISENO.md, sección 1; Puntada v2): cuadrado añil redondeado con una "P" sólida
 * y un único hilo de puntada fucsia que cierra la letra. SVG en línea, sin archivos externos.
 * La "P" usa el color "sobre primario" para verse bien en tema claro y oscuro.
 */
export function LogoMark({ size = 32, className }: { size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      role="img"
      aria-label="Perchas Colombia AI"
      className={className}
    >
      <rect width="32" height="32" rx="9" fill="var(--color-primary)" />
      <path
        d="M12 24.5V8.5h5.2a4.6 4.6 0 0 1 0 9.2H12"
        fill="none"
        stroke="var(--color-on-primary)"
        strokeWidth="2.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M12 24.5c3.2.4 6.6-.2 9.6-2"
        fill="none"
        stroke="var(--color-accent)"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeDasharray="2.2 2"
      />
      <circle cx="22.6" cy="21.9" r="1.3" fill="var(--color-accent)" />
    </svg>
  );
}

/** Wordmark: "Perchas Colombia" en Fraunces 600 + etiqueta "AI" discreta. */
export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-3', className)}>
      <LogoMark size={34} className="shrink-0 drop-shadow-[0_1px_1px_rgba(30,30,40,0.12)]" />
      <span className="flex flex-col leading-none">
        <span className="font-display text-[1.125rem] font-semibold tracking-[-0.005em] text-ink">Perchas Colombia</span>
        <span className="mt-1 text-eyebrow font-semibold uppercase text-accent">Asistente AI</span>
      </span>
    </span>
  );
}
