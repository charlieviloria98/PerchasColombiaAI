import { forwardRef, useId } from 'react';
import type { InputHTMLAttributes, ReactNode, SelectHTMLAttributes } from 'react';
import { CircleX } from 'lucide-react';
import { cn } from '../../lib/format';

export interface FieldControlProps {
  id: string;
  'aria-describedby'?: string;
  'aria-invalid'?: boolean;
}

export interface FormFieldProps {
  label: string;
  hint?: string;
  /** Mensaje que dice qué hacer ("Escriba un nombre para la campaña."). */
  error?: ReactNode;
  children: (props: FieldControlProps) => ReactNode;
  className?: string;
}

/**
 * Etiqueta siempre visible + ayuda + error enlazados con aria-describedby.
 * Uso: <FormField label="Nombre" error={e}>{(p) => <TextInput {...p} />}</FormField>
 */
export function FormField({ label, hint, error, children, className }: FormFieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errId = `${id}-err`;
  const describedBy = [hint ? hintId : null, error ? errId : null].filter(Boolean).join(' ') || undefined;
  return (
    <div className={cn('space-y-1.5', className)}>
      <label htmlFor={id} className="block text-small font-medium text-ink-2">
        {label}
      </label>
      {children({ id, 'aria-describedby': describedBy, 'aria-invalid': error ? true : undefined })}
      {hint ? (
        <p id={hintId} className="text-small text-ink-muted">
          {hint}
        </p>
      ) : null}
      {error ? (
        <div id={errId} className="flex items-start gap-1.5 rounded-md bg-sem-error-bg px-2.5 py-1.5 text-small font-semibold text-sem-error-fg">
          <CircleX size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
          <div>{error}</div>
        </div>
      ) : null}
    </div>
  );
}

export const TextInput = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function TextInput(
  { className, ...rest },
  ref,
) {
  return (
    <input
      ref={ref}
      className={cn(
        'field-control aria-[invalid=true]:border-sem-error-fg aria-[invalid=true]:shadow-[0_0_0_3px_color-mix(in_srgb,var(--sem-error-fg)_18%,transparent)]',
        className,
      )}
      {...rest}
    />
  );
});

export const SelectInput = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(function SelectInput(
  { className, children, ...rest },
  ref,
) {
  return (
    <select ref={ref} className={cn('field-control', className)} {...rest}>
      {children}
    </select>
  );
});

/** Interruptor con texto "Activado / Desactivado" al lado. */
export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="group inline-flex min-h-touch items-center gap-3 rounded-md disabled:cursor-not-allowed disabled:opacity-60"
    >
      <span
        aria-hidden="true"
        className={cn(
          'relative h-7 w-12 rounded-full border transition-colors duration-base ease-out',
          checked ? 'border-primary bg-primary' : 'border-line-strong bg-surface-3',
        )}
      >
        <span
          className={cn(
            'absolute top-[3px] h-5 w-5 rounded-full shadow-soft transition-transform duration-base ease-out',
            checked ? 'translate-x-[22px] bg-primary-on' : 'translate-x-[3px] bg-ink-muted',
          )}
        />
      </span>
      <span className="text-base font-semibold text-ink">{checked ? 'Activado' : 'Desactivado'}</span>
    </button>
  );
}
