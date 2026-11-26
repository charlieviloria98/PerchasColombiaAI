import { LockKeyhole } from 'lucide-react';
import { Button } from '../ui/Button';
import { Logo } from '../ui/Logo';

/** Pantalla que reemplaza al panel cuando el backend responde 401. */
export function UnauthorizedScreen() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 bg-bg px-6 text-center">
      <Logo />
      <LockKeyhole size={40} aria-hidden="true" className="text-primary" />
      <h1 className="max-w-prose font-display text-h1-sm font-semibold text-ink sm:text-h1">
        Abra el panel desde el acceso directo Perchas Colombia AI
      </h1>
      <p className="max-w-prose text-base text-ink-2">
        Por seguridad, el panel solo se abre con el acceso directo que se instaló en este computador. Cierre esta
        pestaña, abra el acceso directo y vuelva a intentarlo. Sus datos están a salvo.
      </p>
      <Button variant="secondary" onClick={() => window.location.reload()}>
        Intentar de nuevo
      </Button>
    </main>
  );
}
