import { useEffect } from 'react';
import type { ReactNode } from 'react';
import { LoaderCircle } from 'lucide-react';
import { goToLogin, LOGIN_PATH } from '../../api/auth';
import { cn } from '../../lib/format';
import { LogoMark } from '../ui/Logo';

/**
 * Fondo de marca compartido por las pantallas sin sesión (docs/DISENO-REDXORIA.md 8.1–8.2):
 * lienzo oscuro, un único halo rojo y una retícula de puntos que se desvanece en los bordes.
 */
export function BrandBackdrop({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn('relative isolate flex min-h-[100dvh] items-center justify-center overflow-hidden bg-bg px-6', className)}>
      <div aria-hidden="true" className="brand-halo halo-in absolute inset-0 -z-10" />
      <div aria-hidden="true" className="grid-dots absolute inset-0 -z-10" />
      {children}
    </div>
  );
}

/** Pantalla de carga de marca: «REDXORIA» mientras se decide a dónde ir. */
export function BrandLoading({ label }: { label: string }) {
  return (
    <BrandBackdrop>
      <div className="rise-in flex flex-col items-center text-center" role="status" aria-live="polite">
        <LogoMark size={48} decorative />
        <p className="wordmark mt-5 text-[1.125rem] text-ink">REDXORIA</p>
        <p className="mt-6 inline-flex items-center gap-2 text-small text-ink-2">
          <LoaderCircle size={16} aria-hidden="true" className="spin-motion text-brand" />
          {label}
        </p>
      </div>
    </BrandBackdrop>
  );
}

/**
 * Sin sesión (el programa respondió 401): lo primero que se ve es REDXORIA y se va de inmediato
 * a `/login`, sin mostrar contenido privado. Si por algún motivo ya se está en `/login`
 * (desarrollo sin el programa), no se redirige otra vez: se ofrece el enlace.
 */
export function UnauthorizedScreen() {
  const onLogin = typeof window !== 'undefined' && window.location.pathname === LOGIN_PATH;
  useEffect(() => {
    if (!onLogin) goToLogin();
  }, [onLogin]);

  return (
    <main className="min-h-[100dvh] bg-bg">
      <h1 className="sr-only">Iniciar sesión en REDXORIA</h1>
      {onLogin ? (
        <BrandBackdrop>
          <div className="flex flex-col items-center text-center">
            <LogoMark size={48} decorative />
            <p className="wordmark mt-5 text-[1.125rem] text-ink">REDXORIA</p>
            <a
              href={LOGIN_PATH}
              className="mt-8 inline-flex min-h-touch items-center rounded-md bg-primary px-5 font-semibold text-primary-on hover:bg-primary-hover"
            >
              Iniciar sesión
            </a>
          </div>
        </BrandBackdrop>
      ) : (
        <BrandLoading label="Abriendo el inicio de sesión…" />
      )}
    </main>
  );
}
