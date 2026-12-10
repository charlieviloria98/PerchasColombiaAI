import { useEffect, useId, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { ShieldAlert } from 'lucide-react';
import { userMessage } from '../../api/client';
import { isCodeServiceMissing, isWrongCode, requestConfirmationCode } from '../../api/confirmation';
import type { CriticalAction } from '../../api/confirmation';
import { useFocusTrap } from '../../lib/hooks';
import { Button } from './Button';

export interface ConfirmationCodeDialogProps {
  open: boolean;
  accion: CriticalAction;
  title: string;
  /** Qué va a pasar, en lenguaje simple. */
  description: ReactNode;
  /** Advertencia que debe leerse antes de pedir el código. */
  warning?: ReactNode;
  confirmLabel: string;
  /** Campos adicionales (p. ej. frase de paso) que se muestran junto al código. */
  children?: ReactNode;
  /** `false` mantiene deshabilitado el envío (campos extra incompletos). */
  extraValid?: boolean;
  /**
   * Si el programa aún no ofrece códigos (404), permite continuar sin código
   * (el backend sigue exigiendo lo que corresponda). Por defecto no.
   */
  allowWithoutCode?: boolean;
  /** Envía la acción con el código. Debe lanzar si falla; el mensaje se muestra aquí. */
  onSubmit: (codigo: string | undefined) => Promise<void>;
  onClose: () => void;
}

type Step = 'inicio' | 'codigo' | 'sin_servicio';

/**
 * Diálogo accesible de "código de confirmación" (F7-04): 1) solicitar el código, 2) escribirlo, 3) enviar.
 * role="alertdialog", foco atrapado, Esc cierra, errores en una región role="alert".
 *
 * Uso:
 *   <ConfirmationCodeDialog open accion="desactivar_aprobacion" title="..." description="..."
 *     confirmLabel="Desactivar" onSubmit={(codigo) => desactivar(codigo)} onClose={...} />
 */
export function ConfirmationCodeDialog({
  open,
  accion,
  title,
  description,
  warning,
  confirmLabel,
  children,
  extraValid = true,
  allowWithoutCode = false,
  onSubmit,
  onClose,
}: ConfirmationCodeDialogProps) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const descId = useId();
  const codeId = useId();
  const [step, setStep] = useState<Step>('inicio');
  const [code, setCode] = useState('');
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [expires, setExpires] = useState<number | null>(null);
  const [where, setWhere] = useState<string>();
  const [remaining, setRemaining] = useState(0);

  useEffect(() => {
    if (open) return;
    setStep('inicio');
    setCode('');
    setError(undefined);
    setBusy(false);
    setExpires(null);
  }, [open]);

  useEffect(() => {
    if (expires === null) return;
    const tick = () => setRemaining(Math.max(0, Math.ceil((expires - Date.now()) / 1000)));
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [expires]);

  useFocusTrap(ref, open, busy ? undefined : onClose, '[data-initial-focus]');

  if (!open) return null;

  const request = async () => {
    setBusy(true);
    setError(undefined);
    try {
      const r = await requestConfirmationCode(accion);
      setExpires(Date.now() + r.expira_en_segundos * 1000);
      setWhere(r.donde);
      setCode('');
      setStep('codigo');
    } catch (err) {
      if (isCodeServiceMissing(err)) {
        setStep('sin_servicio');
      } else {
        setError(userMessage(err));
      }
    } finally {
      setBusy(false);
    }
  };

  const submit = async (withCode: string | undefined) => {
    setBusy(true);
    setError(undefined);
    try {
      await onSubmit(withCode);
    } catch (err) {
      setError(
        isWrongCode(err)
          ? 'El código no es correcto o ya venció. Revise los dígitos o pida un código nuevo.'
          : userMessage(err),
      );
    } finally {
      setBusy(false);
    }
  };

  const expired = step === 'codigo' && expires !== null && remaining === 0;
  const mm = Math.floor(remaining / 60);
  const ss = String(remaining % 60).padStart(2, '0');
  const codeOk = /^\d{4,8}$/.test(code);

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-[var(--scrim)]" aria-hidden="true" onClick={busy ? undefined : onClose} />
      <div
        ref={ref}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descId}
        tabIndex={-1}
        className="relative max-h-[90vh] w-full max-w-md overflow-y-auto rounded-xl border border-line bg-surface p-6 shadow-modal"
      >
        <div className="flex items-start gap-3">
          <ShieldAlert size={24} aria-hidden="true" className="mt-0.5 shrink-0 text-accent" />
          <div className="min-w-0">
            <h2 id={titleId} className="text-h2 font-semibold text-ink">
              {title}
            </h2>
            <div id={descId} className="mt-2 space-y-2 text-base text-ink-2">
              <div>{description}</div>
              {warning ? (
                <div className="rounded-md border border-[color-mix(in_srgb,var(--sem-aviso-fg)_25%,transparent)] bg-sem-aviso-bg px-4 py-3 text-small font-semibold text-sem-aviso-fg">
                  {warning}
                </div>
              ) : null}
            </div>
          </div>
        </div>

        <div className="mt-5 space-y-4">
          {step === 'inicio' ? (
            <p className="text-base text-ink">
              Por seguridad, esta acción pide un código de confirmación. Pulse «Pedir código»: el programa lo muestra en la ventana negra del lanzador (no en esta página) y usted lo escribe aquí.
            </p>
          ) : null}

          {step === 'sin_servicio' ? (
            <p role="status" className="rounded-md bg-sem-info-bg p-3 text-small font-semibold text-sem-info-fg">
              {allowWithoutCode
                ? 'El programa todavía no entrega códigos de confirmación. Puede continuar sin código: el programa volverá a verificar la acción.'
                : 'El programa todavía no entrega códigos de confirmación, así que esta acción no está disponible por ahora. No se cambió nada.'}
            </p>
          ) : null}

          {step === 'codigo' ? (
            <div>
              <label htmlFor={codeId} className="mb-1 block text-small font-semibold text-ink">
                Código de confirmación
              </label>
              <input
                id={codeId}
                className="field-control num text-center text-h2 tracking-[0.4em]"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={8}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
                aria-describedby={`${codeId}-ayuda`}
              />
              <p id={`${codeId}-ayuda`} className="mt-1 text-small text-ink-2">
                {expired ? 'El código venció. Pida uno nuevo.' : `${where ?? 'Léalo en la ventana negra del lanzador.'} Escriba solo los dígitos. Vence en ${mm}:${ss}.`}
              </p>
            </div>
          ) : null}

          {step !== 'inicio' && children ? <div className="space-y-4">{children}</div> : null}

          <div aria-live="assertive">
            {error ? (
              <p role="alert" className="rounded-md bg-sem-error-bg p-3 text-small font-semibold text-sem-error-fg">
                {error}
              </p>
            ) : null}
          </div>
        </div>

        <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" onClick={onClose} disabled={busy} data-initial-focus>
            Cancelar
          </Button>
          {step === 'inicio' ? (
            <Button variant="primary" onClick={() => void request()} loading={busy} loadingLabel="Pidiendo código...">
              Pedir código
            </Button>
          ) : null}
          {step === 'codigo' ? (
            <>
              <Button variant="secondary" onClick={() => void request()} disabled={busy}>
                Pedir otro código
              </Button>
              <Button
                variant="danger"
                onClick={() => void submit(code)}
                disabled={!codeOk || expired || !extraValid}
                loading={busy}
                loadingLabel="Enviando..."
              >
                {confirmLabel}
              </Button>
            </>
          ) : null}
          {step === 'sin_servicio' && allowWithoutCode ? (
            <Button variant="danger" onClick={() => void submit(undefined)} disabled={!extraValid} loading={busy} loadingLabel="Enviando...">
              {confirmLabel}
            </Button>
          ) : null}
        </div>
      </div>
    </div>,
    document.body,
  );
}
