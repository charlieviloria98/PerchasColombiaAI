import { CircleX } from 'lucide-react';
import { ApiError, userMessage } from '../../api/client';
import { Button } from './Button';

export interface ErrorStateProps {
  /** Qué pasó, en palabras simples. */
  message?: string;
  error?: unknown;
  onRetry?: () => void;
  retrying?: boolean;
}

/**
 * Error de pantalla: qué pasó, qué sigue seguro, "Intentar de nuevo" y detalles técnicos plegados.
 */
export function ErrorState({ message, error, onRetry, retrying }: ErrorStateProps) {
  const text = message ?? (error ? userMessage(error) : 'No pudimos cargar esta pantalla.');
  const code = error instanceof ApiError ? `${error.code} (HTTP ${error.status})` : error instanceof Error ? error.name : 'desconocido';
  return (
    <div role="alert" className="flex flex-col items-center px-4 py-10 text-center">
      <span className="inline-flex h-14 w-14 items-center justify-center rounded-full bg-sem-error-bg">
        <CircleX size={28} aria-hidden="true" className="text-sem-error-fg" />
      </span>
      <h2 className="mt-3 text-h3 font-semibold text-ink">No pudimos cargar esta información</h2>
      <p className="mt-1 max-w-prose text-base text-ink-2">{text}</p>
      <p className="mt-1 max-w-prose text-small text-ink-muted">Sus datos están a salvo.</p>
      {onRetry ? (
        <Button className="mt-5" variant="secondary" onClick={onRetry} loading={retrying} loadingLabel="Intentando...">
          Intentar de nuevo
        </Button>
      ) : null}
      <details className="mt-4 text-small text-ink-muted">
        <summary className="cursor-pointer rounded-sm px-1 py-1 text-brand-fg underline-offset-2 hover:underline">
          Ver detalles técnicos
        </summary>
        <p className="mt-2 font-mono text-[0.875rem] text-ink-2">
          Código: {code}
          <br />
          Hora: {new Date().toLocaleString('es-CO', { timeZone: 'America/Bogota' })}
        </p>
      </details>
    </div>
  );
}

/** Banner de "sin conexión con el servidor local" (DISENO.md 6.12). */
export function ServerOfflineBanner() {
  return (
    <div role="alert" className="flex items-start gap-3 rounded-lg border border-[color-mix(in_srgb,var(--sem-error-fg)_35%,transparent)] bg-sem-error-bg p-4 text-sem-error-fg">
      <CircleX size={20} aria-hidden="true" className="mt-0.5 shrink-0" />
      <p className="text-base font-semibold">
        No puedo hablar con el programa de Perchas en este computador. Revise que esté encendido (ventana negra abierta).
      </p>
    </div>
  );
}
