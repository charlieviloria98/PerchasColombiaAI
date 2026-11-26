import { forwardRef } from 'react';
import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { LoaderCircle } from 'lucide-react';
import { cn } from '../../lib/format';

export type ButtonVariant = 'primary' | 'secondary' | 'tertiary' | 'danger';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  /** Muestra spinner y deshabilita. El ancho no cambia. */
  loading?: boolean;
  /** Texto en gerundio mientras carga ("Guardando..."). */
  loadingLabel?: string;
  /** Icono a la izquierda (16 o 20 px, aria-hidden). */
  icon?: ReactNode;
}

const VARIANTS: Record<ButtonVariant, string> = {
  primary: 'bg-primary text-primary-on hover:bg-primary-hover',
  secondary: 'border-[1.5px] border-line-strong bg-transparent text-ink hover:bg-surface-3',
  tertiary: 'bg-transparent text-primary hover:underline',
  danger: 'bg-danger text-danger-on hover:opacity-90',
};

/**
 * Botón del sistema de diseño. Una sola acción primaria por vista.
 * Uso: <Button variant="primary" loading={saving} loadingLabel="Guardando...">Guardar cambios</Button>
 */
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'primary', loading = false, loadingLabel, icon, className, children, disabled, type = 'button', ...rest },
  ref,
) {
  const isDisabled = disabled || loading;
  return (
    <button
      ref={ref}
      type={type}
      disabled={isDisabled}
      aria-busy={loading || undefined}
      className={cn(
        'inline-flex min-h-touch items-center justify-center gap-2 rounded-md px-4 text-base font-semibold',
        'transition-colors duration-fast ease-out active:translate-y-px',
        'disabled:cursor-not-allowed disabled:opacity-50',
        VARIANTS[variant],
        className,
      )}
      {...rest}
    >
      {loading ? (
        <LoaderCircle size={16} aria-hidden="true" className="spin-motion" />
      ) : (
        icon
      )}
      <span>{loading && loadingLabel ? loadingLabel : children}</span>
    </button>
  );
});

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** Obligatorio: el icono va solo. */
  label: string;
  children: ReactNode;
}

/** Botón de solo icono de 44 x 44 con aria-label obligatorio. */
export function IconButton({ label, children, className, type = 'button', ...rest }: IconButtonProps) {
  return (
    <button
      type={type}
      aria-label={label}
      title={label}
      className={cn(
        'inline-flex h-11 w-11 items-center justify-center rounded-md text-ink transition-colors duration-fast ease-out',
        'hover:bg-surface-3 disabled:cursor-not-allowed disabled:opacity-50',
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}
