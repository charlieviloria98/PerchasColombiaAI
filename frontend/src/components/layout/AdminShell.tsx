import { useEffect, useState } from 'react';
import { Link, Navigate, Outlet } from 'react-router-dom';
import { LogOut } from 'lucide-react';
import { clearViewingAs, isAdmin, logout, useSession } from '../../api/auth';
import { AVISO_PRIVACIDAD_PIE, RUTA_PRIVACIDAD } from '../../legal/avisos';
import { Button } from '../ui/Button';
import { LogoMark } from '../ui/Logo';
import { SessionLoading } from '../ui/Skeleton';
import { ThemeToggle } from './Topbar';

/**
 * Armazón de la vista exclusiva del administrador de la plataforma (ruta `/admin`): sin el menú
 * lateral ni la barra del panel de un negocio. Cabecera con la marca REDXORIA + «Administración»,
 * la persona, el tema y «Cerrar sesión». Quien no es administrador vuelve a su panel (`/`); los
 * datos los protege además el programa (los `/api/admin/*` exigen al superadministrador).
 */
export function AdminShell() {
  const session = useSession();
  const [leaving, setLeaving] = useState(false);
  const admin = isAdmin(session.data, session.error);

  // Estar en Administración es haber salido del modo «Viendo como».
  useEffect(() => {
    if (admin) clearViewingAs();
  }, [admin]);

  if (session.isLoading) {
    return (
      <main className="mx-auto w-full max-w-page px-4 py-10 sm:px-6 lg:px-10">
        <SessionLoading />
      </main>
    );
  }
  const data = session.data;
  if (!admin || !data) return <Navigate to="/" replace />;

  const name = data.usuario.nombre || data.usuario.correo;

  return (
    <div className="min-h-screen bg-bg">
      <a
        href="#contenido"
        className="sr-only z-[80] rounded-md bg-primary px-4 py-2 font-semibold text-primary-on focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
      >
        Saltar al contenido
      </a>
      <header className="sticky top-0 z-40 border-b border-line bg-[color-mix(in_srgb,var(--color-bg)_80%,transparent)] backdrop-blur-md">
        <div className="mx-auto flex h-16 w-full max-w-page items-center gap-3 px-4 sm:px-6 lg:px-10">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <LogoMark size={30} decorative className="shrink-0" />
            <span className="wordmark text-[0.9375rem] text-ink">REDXORIA</span>
            <span aria-hidden="true" className="h-5 w-px shrink-0 bg-line" />
            <span className="eyebrow truncate text-brand-fg">Administración</span>
          </div>
          <div className="hidden min-w-0 text-right md:block">
            <p className="truncate text-small font-semibold text-ink">{name}</p>
            <p className="truncate text-chip text-ink-muted">
              {data.emergencia ? 'Acceso de emergencia (administrador)' : 'Administrador de la plataforma'}
            </p>
          </div>
          <ThemeToggle />
          <Button
            variant="tertiary"
            icon={<LogOut size={18} aria-hidden="true" />}
            loading={leaving}
            loadingLabel="Cerrando sesión…"
            onClick={() => {
              setLeaving(true);
              void logout();
            }}
          >
            <span className="max-sm:sr-only">Cerrar sesión</span>
          </Button>
        </div>
      </header>
      <main
        id="contenido"
        tabIndex={-1}
        className="fade-in mx-auto w-full max-w-page px-4 py-6 outline-none sm:px-6 sm:py-8 lg:px-10 lg:py-10"
      >
        <Outlet />
      </main>
      <footer className="mx-auto w-full max-w-page px-4 pb-8 pt-2 text-small text-ink-muted sm:px-6 lg:px-10">
        <p>
          {AVISO_PRIVACIDAD_PIE}{' '}
          <Link to={RUTA_PRIVACIDAD} className="font-semibold text-brand-fg underline decoration-1 underline-offset-[3px]">
            Ver política de privacidad
          </Link>
        </p>
      </footer>
    </div>
  );
}
