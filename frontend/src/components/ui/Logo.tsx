import { cn } from '../../lib/format';

/**
 * Logotipo de REDXORIA (docs/DISENO-REDXORIA.md, «Marca»): cuadrado rojo redondeado con una «X»
 * de dos trazos; el descendente opaco y el ascendente al 55 % («hilo que cruza», sin degradado).
 * Si acompaña al texto «REDXORIA» visible, pasar `decorative` para no leer la marca dos veces.
 */
export function LogoMark({
  size = 32,
  className,
  decorative = false,
}: {
  size?: number;
  className?: string;
  decorative?: boolean;
}) {
  const a11y = decorative ? { 'aria-hidden': true as const } : { role: 'img', 'aria-label': 'REDXORIA' };
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" focusable="false" className={className} {...a11y}>
      <rect width="32" height="32" rx="9" fill="var(--color-brand)" />
      <path d="M10 10L22 22" stroke="#FFFFFF" strokeWidth="2.6" strokeLinecap="round" />
      <path d="M22 10L10 22" stroke="#FFFFFF" strokeOpacity="0.55" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  );
}

/** Variante monocroma: solo la «X» en `currentColor`. */
export function LogoGlyph({ size = 20, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false" className={className}>
      <path d="M10 10L22 22" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" />
      <path d="M22 10L10 22" stroke="currentColor" strokeOpacity="0.55" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  );
}

/** Wordmark: logotipo + «REDXORIA» en mayúsculas con tracking 0.14em. */
export function Logo({ className, size = 32 }: { className?: string; size?: number }) {
  return (
    <span className={cn('inline-flex items-center gap-2.5', className)}>
      <LogoMark size={size} decorative className="shrink-0" />
      <span className="wordmark text-[1.0625rem] leading-none text-ink">REDXORIA</span>
    </span>
  );
}
