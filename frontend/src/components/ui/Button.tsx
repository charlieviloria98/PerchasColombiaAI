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
  primary:
    'bg-primary text-primary-on shadow-[inset_0_1px_0_rgb(255_255_255/0.18)] hover:bg-primary-hover enabled:active:bg-primary-press',
  secondary: 'border border-line-strong bg-surface-2 text-ink hover:bg-surface-3 enabled:active:bg-overlay-press',
  tertiary: 'bg-transparent text-brand-fg underline-offset-4 hover:bg-primary-soft hover:underline',
  danger: 'bg-danger text-danger-on hover:brightness-[0.94]',
};

/** Deshabilitado sin opacidad (no "ensucia" el color): superficie hundida y texto tenue. */
const DISABLED =
  'disabled:cursor-not-allowed disabled:border disabled:border-line disabled:bg-surface-3 disabled:text-ink-muted disabled:shadow-none disabled:brightness-100 disabled:hover:bg-surface-3';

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
        'inline-flex min-h-touch items-center justify-center gap-2 rounded-md px-5 text-base font-semibold',
        'transition-[background-color,box-shadow,border-color,color,filter,transform] duration-fast ease-out enabled:active:translate-y-px',
        VARIANTS[variant],
        variant === 'tertiary' ? 'disabled:cursor-not-allowed disabled:text-ink-muted disabled:no-underline' : DISABLED,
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
        'inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-ink-2 transition-colors duration-fast ease-out',
        'hover:bg-overlay-hover hover:text-ink disabled:cursor-not-allowed disabled:text-ink-muted disabled:hover:bg-transparent',
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}
