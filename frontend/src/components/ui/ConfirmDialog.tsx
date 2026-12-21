import { useEffect, useId, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { ShieldCheck, TriangleAlert } from 'lucide-react';
import { useFocusTrap } from '../../lib/hooks';
import { Button } from './Button';

export interface ConfirmDialogProps {
  open: boolean;
  /** Título como pregunta: "¿Pausar toda la automatización?" */
  title: string;
  /** Consecuencia concreta en lenguaje simple. */
  description: ReactNode;
  /** Qué NO se pierde. */
  keeps?: ReactNode;
  confirmLabel: string;
  /** "danger" para acciones peligrosas; "primary" para confirmaciones simples. */
  tone?: 'danger' | 'primary';
  /** Palabra que hay que escribir para activar el botón ("PAUSAR", "RESTAURAR"). */
  requireText?: string;
  /** Contenido adicional bajo la descripción (p. ej. un campo opcional «Motivo»). */
  children?: ReactNode;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/**
 * Diálogo de confirmación (role="alertdialog"). Foco inicial en "Cancelar", Esc cierra,
 * el foco queda atrapado. Con `requireText`, el botón peligroso se activa solo al escribir esa palabra.
 *
 * Uso:
 *   <ConfirmDialog open title="¿Restaurar este respaldo?" description="..." confirmLabel="Restaurar"
 *     requireText="RESTAURAR" onConfirm={...} onCancel={...} />
 */
export function ConfirmDialog({
  open,
  title,
  description,
  keeps,
  confirmLabel,
  tone = 'danger',
  requireText,
  children,
  busy = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const descId = useId();
  const inputId = useId();
  const [typed, setTyped] = useState('');

  useEffect(() => {
    if (!open) setTyped('');
  }, [open]);

  useFocusTrap(ref, open, onCancel, '[data-initial-focus]');

  if (!open) return null;

  const unlocked = !requireText || typed.trim() === requireText;

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-end justify-center p-3 sm:items-center sm:p-4">
      <div className="scrim-in absolute inset-0 bg-[var(--scrim)]" aria-hidden="true" onClick={onCancel} />
      <div
        ref={ref}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descId}
        tabIndex={-1}
        className="dialog-in relative max-h-[calc(100dvh-1.5rem)] w-full max-w-[440px] overflow-y-auto overscroll-contain rounded-xl border border-line bg-surface p-6 shadow-modal"
      >
        <div className="flex items-start gap-3">
          <span
            className={
              tone === 'danger'
                ? 'inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-sem-error-bg text-sem-error-fg'
                : 'inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-sem-aviso-bg text-sem-aviso-fg'
            }
          >
            <TriangleAlert size={20} aria-hidden="true" />
          </span>
          <div>
            <h2 id={titleId} className="text-h2 font-semibold text-ink">
              {title}
            </h2>
            <div id={descId} className="mt-2 space-y-2 text-base text-ink-2">
              <div>{description}</div>
              {keeps ? (
                <div className="flex items-start gap-2 text-ink">
                  <ShieldCheck size={18} aria-hidden="true" className="mt-0.5 shrink-0 text-sem-exito-fg" />
                  <div>{keeps}</div>
                </div>
              ) : null}
            </div>
          </div>
        </div>

        {children ? <div className="mt-4">{children}</div> : null}

        {requireText ? (
          <div className="mt-4">
            <label htmlFor={inputId} className="mb-1 block text-small font-semibold text-ink">
              Para continuar, escriba {requireText}
            </label>
            <input
              id={inputId}
              type="text"
              autoComplete="off"
              // Palabras en MAYÚSCULAS (PAUSAR): el teclado del celular las escribe así. Un nombre propio, tal cual.
              autoCapitalize={requireText === requireText.toUpperCase() ? 'characters' : 'off'}
              spellCheck={false}
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              className="field-control"
            />
          </div>
        ) : null}

        <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" onClick={onCancel} data-initial-focus disabled={busy}>
            Cancelar
          </Button>
          <Button
            variant={tone}
            onClick={onConfirm}
            disabled={!unlocked}
            loading={busy}
            loadingLabel="Procesando..."
            aria-describedby={requireText && !unlocked ? descId : undefined}
          >
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
