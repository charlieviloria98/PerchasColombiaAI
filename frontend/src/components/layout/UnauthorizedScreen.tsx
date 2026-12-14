import { LockKeyhole } from 'lucide-react';
import { goToLogin } from '../../api/auth';
import { Button } from '../ui/Button';
import { Logo } from '../ui/Logo';

/** Pantalla que reemplaza al panel cuando el backend responde 401 (sesión cerrada o caducada). */
export function UnauthorizedScreen() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 bg-bg px-6 text-center">
      <Logo />
      <LockKeyhole size={40} aria-hidden="true" className="text-primary" />
      <h1 className="max-w-prose font-display text-h1-sm font-semibold text-ink sm:text-h1">Su sesión terminó</h1>
      <p className="max-w-prose text-base text-ink-2">
        Por seguridad, la sesión se cierra después de un tiempo sin uso o cuando el programa se reinicia. Vuelva a
        iniciar sesión con su cuenta de Google. Sus datos están a salvo.
      </p>
      <Button onClick={() => goToLogin()}>Iniciar sesión</Button>
    </main>
  );
}
