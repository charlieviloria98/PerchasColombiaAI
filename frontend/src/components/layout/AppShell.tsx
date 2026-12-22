import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, Navigate, Outlet, useLocation } from 'react-router-dom';
import { X } from 'lucide-react';
import { NETWORK_LABELS } from '../../api/types';
import { summarizeRealMode, useRealMode } from '../../api/realMode';
import { useIsSimulator } from '../../api/hooks';
import { cn } from '../../lib/format';
import { useFocusTrap, useMediaQuery } from '../../lib/hooks';
import { IconButton } from '../ui/Button';
import { AVISO_PRIVACIDAD_PIE, RUTA_PRIVACIDAD } from '../../legal/avisos';
import { SimulatorRibbon } from '../ui/SimulatorBadge';
import { ADMIN_PATH, isAdmin, isViewingAs, useSession } from '../../api/auth';
import { AdminOnlyPanel, CuentaSuspendida, NoClientPanel, ViewingAsBar } from './ClientGate';
import { CommandPalette, useCommandShortcut } from './CommandPalette';
import { NAV_GROUPS } from './nav';
import { SidebarContent } from './Sidebar';
import { Topbar } from './Topbar';
import { SessionLoading } from '../ui/Skeleton';

/** Rutas del menú exclusivas del administrador (D-1). */
const ADMIN_ONLY_PATHS = NAV_GROUPS.flatMap((g) => g.items)
  .filter((i) => i.adminOnly)
  .map((i) => i.path);

function Drawer({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useFocusTrap(ref, true, onClose);
  return (
    <div className="fixed inset-0 z-[55]">
      <div className="scrim-in absolute inset-0 bg-[var(--scrim)]" aria-hidden="true" data-testid="drawer-scrim" onClick={onClose} />
      <div
        ref={ref}
        id="menu-cajon"
        role="dialog"
        aria-modal="true"
        aria-label="Menú de navegación"
        tabIndex={-1}
        className="drawer-in absolute inset-y-0 left-0 w-72 max-w-[calc(100vw-3rem)] border-r border-line bg-sidebar pt-12 shadow-modal"
      >
        <div className="absolute right-2 top-2 z-10">
          <IconButton label="Cerrar menú" onClick={onClose}>
            <X size={20} aria-hidden="true" />
          </IconButton>
        </div>
        <SidebarContent onNavigate={onClose} />
      </div>
    </div>
  );
}

/**
 * Estructura de la aplicación (DISENO.md sección 7):
 * cinta SIMULADOR (condicional) > barra superior > menú lateral (264 px fijo >= 1024 px,
 * cajón < 1024 px) > contenido. Primer elemento enfocable: "Saltar al contenido".
 */
export function AppShell() {
  const isDesktop = useMediaQuery('(min-width: 1024px)');
  const [drawerOpen, setDrawerOpen] = useState(false);
  const settingsSimulator = useIsSimulator();
  const realMode = summarizeRealMode(useRealMode().data);
  const { pathname } = useLocation();
  const session = useSession();
  const admin = isAdmin(session.data, session.error);
  // Sin sesión informada (programa anterior) el panel se comporta como siempre.
  const operational = !session.data || session.data.cliente_activo?.operativo === true;
  const simulator =
    operational && (realMode.known ? realMode.simuladas.length > 0 || realMode.reales.length > 0 : settingsSimulator);
  const adminPath = !admin && session.data ? ADMIN_ONLY_PATHS.some((p) => pathname.startsWith(p)) : false;
  const freePath = pathname.startsWith('/privacidad');
  // El administrador de la plataforma aterriza en Administración; solo ve el panel de un negocio
  // si lo eligió con «Entrar como administrador» (modo «Viendo como»).
  const toAdmin = admin && !!session.data && !isViewingAs(session.data) && !freePath;
  const suspended = session.data?.cliente_activo?.estado === 'suspendido';
  const [paletteOpen, setPaletteOpen] = useState(false);
  const closePalette = useCallback(() => setPaletteOpen(false), []);
  useCommandShortcut(() => setPaletteOpen((v) => !v));
  let content = <Outlet />;
  // Mientras se confirma la sesión no se monta ninguna pantalla con datos (nada privado parpadea).
  if (session.isLoading) content = <SessionLoading />;
  else if (adminPath) content = <AdminOnlyPanel />;
  else if (session.data && suspended && !freePath) content = <CuentaSuspendida session={session.data} />;
  else if (session.data && !operational && !freePath) content = <NoClientPanel session={session.data} />;
  const mainRef = useRef<HTMLElement>(null);
  const first = useRef(true);

  useEffect(() => {
    setDrawerOpen(false);
    if (first.current) {
      first.current = false;
      return;
    }
    mainRef.current?.focus();
    window.scrollTo?.(0, 0);
  }, [pathname]);

  useEffect(() => {
    if (isDesktop) setDrawerOpen(false);
  }, [isDesktop]);

  if (toAdmin) return <Navigate to={ADMIN_PATH} replace />;

  return (
    <div className="min-h-screen bg-bg">
      <a
        href="#contenido"
        className="sr-only z-[80] rounded-md bg-primary px-4 py-2 font-semibold text-primary-on focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
      >
        Saltar al contenido
      </a>

      {simulator ? <SimulatorRibbon
          simuladas={realMode.known ? realMode.simuladas.map((n) => NETWORK_LABELS[n]) : undefined}
          reales={realMode.known ? realMode.reales.map((n) => NETWORK_LABELS[n]) : []}
        /> : null}

      {isDesktop ? (
        <aside
          aria-label="Menú lateral"
          className={cn('fixed bottom-0 left-0 z-30 w-66 border-r border-line bg-sidebar', simulator ? 'top-9' : 'top-0')}
        >
          <SidebarContent />
        </aside>
      ) : null}

      <div className={cn(isDesktop && 'pl-66')}>
        <Topbar
          simulator={simulator}
          drawerOpen={drawerOpen}
          onOpenMenu={() => setDrawerOpen(true)}
          onOpenSearch={() => setPaletteOpen(true)}
          operational={operational && !suspended}
        />
        <main
          id="contenido"
          ref={mainRef}
          tabIndex={-1}
          className="fade-in mx-auto w-full max-w-page px-4 py-6 outline-none sm:px-6 sm:py-8 lg:px-10 lg:py-10"
        >
          {session.data && operational && !suspended && !freePath ? <ViewingAsBar session={session.data} /> : null}
          {content}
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

      {!isDesktop && drawerOpen ? <Drawer onClose={() => setDrawerOpen(false)} /> : null}
      <CommandPalette open={paletteOpen} onClose={closePalette} />
    </div>
  );
}
