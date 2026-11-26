import { cn } from '../../lib/format';

/**
 * Logo provisional (DISENO.md, sección 1): cuadrado añil, "P" de puntada corrida
 * y un hilo fucsia con nudo. SVG en línea, sin archivos externos.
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
      <rect width="32" height="32" rx="8" fill="var(--color-primary)" />
      <g fill="none" stroke="#F6F3ED" strokeWidth="3" strokeLinecap="round" strokeDasharray="4 3">
        <path d="M11 25V7" />
        <path d="M11 7a5 5 0 0 1 0 10" />
      </g>
      <path d="M11 25c3 0 6 2 9 1" fill="none" stroke="var(--color-accent)" strokeWidth="1.5" strokeLinecap="round" />
      <circle cx="22" cy="26" r="1.6" fill="var(--color-accent)" />
    </svg>
  );
}

/** Wordmark: "Perchas Colombia" en Fraunces 600 + etiqueta "AI". */
export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-2.5', className)}>
      <LogoMark />
      <span className="font-display text-[1.0625rem] font-semibold leading-none text-ink">
        Perchas Colombia
        <span className="ml-1.5 inline-block rounded-sm bg-accent px-1.5 py-0.5 align-middle font-sans text-[0.8125rem] font-bold uppercase tracking-wide text-primary-on">
          AI
        </span>
      </span>
    </span>
  );
}
