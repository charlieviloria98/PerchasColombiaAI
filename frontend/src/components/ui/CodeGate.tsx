import { useCallback, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { ACTION_LABELS, needsCode } from '../../api/confirmation';
import type { CriticalAction } from '../../api/confirmation';
import { ConfirmationCodeDialog } from './ConfirmationCodeDialog';

interface Pending {
  accion: CriticalAction;
  run: (codigo?: string) => Promise<unknown>;
  onSuccess?: () => void;
  confirmLabel: string;
  description?: ReactNode;
}

export interface AttemptOptions {
  onSuccess?: () => void;
  /** Errores distintos de "falta el código" (esos abren el diálogo). */
  onError?: (err: unknown) => void;
  /** Texto del botón final del diálogo. */
  confirmLabel?: string;
  description?: ReactNode;
}

/**
 * Acciones críticas con código (F7-04): se intenta la acción SIN código; si el programa responde
 * "falta el código" (428) se abre el diálogo de código y se reintenta con él. Así funciona igual
 * si el servicio de códigos está instalado o no.
 *
 * Uso:
 *   const gate = useCodeGate();
 *   gate.attempt('cambiar_horarios', (codigo) => api.put('/api/schedule', { manana, tarde, codigo }), { onSuccess, onError });
 *   return <>{...}{gate.dialog}</>;
 */
export function useCodeGate() {
  const [pending, setPending] = useState<Pending | null>(null);
  // Botón que abrió el flujo: al cerrar el diálogo el foco vuelve a él (aunque estuviera deshabilitado un momento).
  const opener = useRef<HTMLElement | null>(null);
  const restoreFocus = () => {
    const el = opener.current;
    opener.current = null;
    if (el) window.setTimeout(() => el.isConnected && el.focus(), 0);
  };

  const attempt = useCallback(async (accion: CriticalAction, run: (codigo?: string) => Promise<unknown>, opts: AttemptOptions = {}) => {
    const active = document.activeElement;
    opener.current = active instanceof HTMLElement && active !== document.body ? active : null;
    try {
      await run(undefined);
      opts.onSuccess?.();
    } catch (err) {
      if (needsCode(err)) {
        setPending({ accion, run, onSuccess: opts.onSuccess, confirmLabel: opts.confirmLabel ?? 'Confirmar', description: opts.description });
      } else {
        opts.onError?.(err);
      }
    }
  }, []);

  const dialog = pending ? (
    <ConfirmationCodeDialog
      open
      accion={pending.accion}
      title={`¿Confirmar: ${ACTION_LABELS[pending.accion]}?`}
      description={pending.description ?? `Para ${ACTION_LABELS[pending.accion]} el programa pide un código de confirmación.`}
      confirmLabel={pending.confirmLabel}
      onSubmit={async (codigo) => {
        await pending.run(codigo);
        const done = pending.onSuccess;
        setPending(null);
        restoreFocus();
        done?.();
      }}
      onClose={() => {
        setPending(null);
        restoreFocus();
      }}
    />
  ) : null;

  return { attempt, dialog };
}
