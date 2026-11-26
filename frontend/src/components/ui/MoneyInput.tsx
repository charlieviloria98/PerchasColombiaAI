import { forwardRef } from 'react';
import type { InputHTMLAttributes } from 'react';
import { formatNumber } from '../../lib/format';

export interface MoneyInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange' | 'type'> {
  value: number | null;
  onValueChange: (value: number | null) => void;
}

/** Campo de dinero con prefijo "$" y separador de miles colombiano (1.250.000). */
export const MoneyInput = forwardRef<HTMLInputElement, MoneyInputProps>(function MoneyInput(
  { value, onValueChange, ...rest },
  ref,
) {
  return (
    <div className="relative">
      <span aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-2">
        $
      </span>
      <input
        ref={ref}
        type="text"
        inputMode="numeric"
        autoComplete="off"
        className="field-control pl-7 text-right aria-[invalid=true]:border-2 aria-[invalid=true]:border-sem-error-fg num"
        value={value === null ? '' : formatNumber(value)}
        onChange={(e) => {
          const digits = e.target.value.replace(/\D/g, '');
          onValueChange(digits === '' ? null : Number(digits));
        }}
        {...rest}
      />
    </div>
  );
});
