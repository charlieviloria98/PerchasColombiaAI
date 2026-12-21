import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { CircleCheck, CircleX, Info, TriangleAlert } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { Button } from './Button';

export type ToastTone = 'exito' | 'aviso' | 'error' | 'info';

export interface ToastInput {
  tone: ToastTone;
  title: string;
  message?: string;
}
interface ToastItem extends ToastInput {
  id: number;
}

interface ToastApi {
  push: (t: ToastInput) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

const TONES: Record<ToastTone, { Icon: LucideIcon; cls: string }> = {
  exito: { Icon: CircleCheck, cls: 'text-sem-exito-fg' },
  aviso: { Icon: TriangleAlert, cls: 'text-sem-aviso-fg' },
  error: { Icon: CircleX, cls: 'text-sem-error-fg' },
  info: { Icon: Info, cls: 'text-sem-info-fg' },
};

const MAX_TOASTS = 3;
const SUCCESS_MS = 6000;

let counter = 0;

/**
 * Toasts: éxito desaparece a los 6 s; aviso y error quedan hasta pulsar "Entendido".
 * Máximo 3 apilados. Regiones aria-live (polite; errores assertive).
 * Uso: const toast = useToast(); toast.push({ tone: 'exito', title: 'Listo', message: '...' });
 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: number) => setItems((cur) => cur.filter((t) => t.id !== id)), []);
  const push = useCallback((t: ToastInput) => {
    counter += 1;
    const item: ToastItem = { ...t, id: counter };
    setItems((cur) => [...cur, item].slice(-MAX_TOASTS));
  }, []);
  const api = useMemo(() => ({ push }), [push]);

  const polite = items.filter((t) => t.tone === 'exito' || t.tone === 'info');
  const assertive = items.filter((t) => t.tone === 'error' || t.tone === 'aviso');

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 top-0 z-[70] flex flex-col items-stretch gap-2 p-3 sm:inset-x-auto sm:bottom-0 sm:right-0 sm:top-auto sm:w-[392px] sm:p-4">
        <div aria-live="polite" role="status" className="flex flex-col gap-2">
          {polite.map((t) => (
            <ToastCard key={t.id} item={t} onDismiss={dismiss} />
          ))}
        </div>
        <div aria-live="assertive" role="alert" className="flex flex-col gap-2">
          {assertive.map((t) => (
            <ToastCard key={t.id} item={t} onDismiss={dismiss} />
          ))}
        </div>
      </div>
    </ToastContext.Provider>
  );
}

function ToastCard({ item, onDismiss }: { item: ToastItem; onDismiss: (id: number) => void }) {
  const { Icon, cls } = TONES[item.tone];
  const persistent = item.tone === 'error' || item.tone === 'aviso';
  useEffect(() => {
    if (persistent) return;
    const t = window.setTimeout(() => onDismiss(item.id), SUCCESS_MS);
    return () => window.clearTimeout(t);
  }, [persistent, item.id, onDismiss]);

  return (
    <div className="toast-in pointer-events-auto flex gap-3 rounded-lg border border-line bg-surface p-4 text-ink shadow-pop">
      <Icon size={18} aria-hidden="true" className={`mt-0.5 shrink-0 ${cls}`} />
      <div className="min-w-0 flex-1">
        <p className="text-base font-semibold">{item.title}</p>
        {item.message ? <p className="mt-0.5 text-small text-ink-2">{item.message}</p> : null}
        {persistent ? (
          <Button variant="secondary" className="mt-2 min-h-[36px] px-3 text-small" onClick={() => onDismiss(item.id)}>
            Entendido
          </Button>
        ) : null}
      </div>
    </div>
  );
}

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast debe usarse dentro de <ToastProvider>.');
  return ctx;
}
