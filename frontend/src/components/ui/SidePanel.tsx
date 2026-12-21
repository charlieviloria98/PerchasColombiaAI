import { useId, useRef } from 'react';
import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { X } from 'lucide-react';
import { useFocusTrap } from '../../lib/hooks';
import { IconButton } from './Button';

export interface SidePanelProps {
  open: boolean;
  title: string;
  /** Línea de ayuda bajo el título. */
  description?: string;
  /** Etiqueta pequeña sobre el título. */
  eyebrow?: string;
  onClose: () => void;
  /** Selector del elemento que recibe el foco al abrir (por omisión, el primero enfocable del cuerpo). */
  initialFocus?: string;
  children: ReactNode;
  /** Pie fijo (botones). */
  footer?: ReactNode;
}

/**
 * Panel lateral (docs/DISENO-REDXORIA.md 8.3): entra desde la derecha, 440 px (móvil: pantalla
 * completa), role="dialog" + aria-modal, foco atrapado, Esc y el fondo cierran.
 */
export function SidePanel({ open, title, description, eyebrow, onClose, initialFocus, children, footer }: SidePanelProps) {
  if (!open) return null;
  return createPortal(
    <PanelBody title={title} description={description} eyebrow={eyebrow} onClose={onClose} initialFocus={initialFocus} footer={footer}>
      {children}
    </PanelBody>,
    document.body,
  );
}

function PanelBody({ title, description, eyebrow, onClose, initialFocus, children, footer }: Omit<SidePanelProps, 'open'>) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const descId = useId();
  useFocusTrap(ref, true, onClose, initialFocus ?? '[data-panel-body] input, [data-panel-body] textarea');

  return (
    <div className="fixed inset-0 z-[60] flex justify-end">
      <div className="scrim-in absolute inset-0 bg-[var(--scrim)]" aria-hidden="true" onClick={onClose} />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        tabIndex={-1}
        className="panel-in relative flex h-full w-full flex-col border-line bg-surface shadow-modal sm:max-w-[440px] sm:rounded-l-xl sm:border-l"
      >
        <div className="flex items-start gap-3 border-b border-line px-6 pb-5 pt-6">
          <div className="min-w-0 flex-1">
            {eyebrow ? <p className="eyebrow mb-1.5">{eyebrow}</p> : null}
            <h2 id={titleId} className="text-h2 font-semibold text-ink">
              {title}
            </h2>
            {description ? (
              <p id={descId} className="mt-1 text-base text-ink-2">
                {description}
              </p>
            ) : null}
          </div>
          <IconButton label="Cerrar panel" onClick={onClose} className="-mr-2 -mt-2">
            <X size={20} aria-hidden="true" />
          </IconButton>
        </div>
        <div data-panel-body className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-6 py-6">
          {children}
        </div>
        {footer ? <div className="flex flex-col-reverse gap-2 border-t border-line px-6 py-4 sm:flex-row sm:justify-end">{footer}</div> : null}
      </div>
    </div>
  );
}
