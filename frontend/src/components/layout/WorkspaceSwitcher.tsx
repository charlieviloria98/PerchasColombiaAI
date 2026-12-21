import { useEffect, useId, useRef, useState } from 'react';
import type { KeyboardEvent as ReactKeyboardEvent } from 'react';
import { Link } from 'react-router-dom';
import { Building2, Check, ChevronsUpDown, Eye, LogOut, Monitor, Moon, Sun } from 'lucide-react';
import { logout, useSession } from '../../api/auth';
import type { Sesion } from '../../api/auth';
import { cn } from '../../lib/format';
import { readStoredTheme, setTheme, THEME_LABELS, THEME_ORDER } from '../../lib/theme';
import type { ThemePreference } from '../../lib/theme';
import { LogoMark } from '../ui/Logo';

const THEME_ICONS = { system: Monitor, light: Sun, dark: Moon } as const;

function roleLabel(session: Sesion): string {
  if (session.emergencia) return 'Acceso de emergencia (administrador)';
  return session.usuario.rol === 'admin' ? 'Administrador de la plataforma' : 'Cliente';
}

const ITEM =
  'flex min-h-touch w-full items-center gap-3 rounded-md px-3 text-left text-base font-medium text-ink-2 outline-none transition-colors duration-fast ease-out hover:bg-overlay-hover hover:text-ink focus-visible:bg-overlay-hover focus-visible:text-ink';

/**
 * Esquina superior izquierda con sesión (docs/DISENO-REDXORIA.md 7.1): «REDXORIA» + nombre de la
 * empresa activa. Abre un menú (role="menu") con la persona, «Administración → Panel de negocios»
 * (solo si `rol === 'admin'`), el tema y «Cerrar sesión». Flechas, Inicio/Fin, Esc y clic fuera.
 */
export function WorkspaceSwitcher({ onNavigate }: { onNavigate?: () => void }) {
  const session = useSession();
  const [open, setOpen] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [theme, setThemeState] = useState<ThemePreference>(readStoredTheme);
  const wrapper = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const menuId = useId();

  const data = session.data;
  const company = data?.cliente_activo?.nombre ?? null;

  useEffect(() => {
    if (!open) return;
    // Foco al primer elemento del menú al abrir.
    menu.current?.querySelector<HTMLElement>('[role^="menuitem"]')?.focus();
    const onClick = (e: MouseEvent) => {
      if (wrapper.current && !wrapper.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onClick);
    return () => document.removeEventListener('mousedown', onClick);
  }, [open]);

  // Sin sesión: solo la marca, sin menú.
  if (!data) {
    return (
      <div className="flex h-14 w-full items-center gap-3 rounded-md px-2.5">
        <LogoMark size={28} decorative className="shrink-0" />
        <span className="wordmark text-[0.9375rem] text-ink">REDXORIA</span>
      </div>
    );
  }

  const admin = data.usuario.rol === 'admin';
  const name = data.usuario.nombre || data.usuario.correo;

  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) button.current?.focus();
  };

  const onMenuKey = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const items = Array.from(menu.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]:not([aria-disabled="true"])') ?? []);
    const idx = items.indexOf(document.activeElement as HTMLElement);
    const go = (i: number) => items[(i + items.length) % items.length]?.focus();
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      close();
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      go(idx + 1);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      go(idx - 1);
    } else if (e.key === 'Home') {
      e.preventDefault();
      go(0);
    } else if (e.key === 'End') {
      e.preventDefault();
      go(items.length - 1);
    } else if (e.key === 'Tab') {
      setOpen(false);
    }
  };

  const chooseTheme = (pref: ThemePreference) => {
    setThemeState(pref);
    setTheme(pref);
  };

  return (
    <div ref={wrapper} className="relative">
      <button
        ref={button}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={`Espacio de trabajo: ${company ?? 'REDXORIA'}`}
        onClick={() => setOpen((v) => !v)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown' && !open) {
            e.preventDefault();
            setOpen(true);
          }
        }}
        className={cn(
          'group flex h-14 w-full items-center gap-3 rounded-md border border-line bg-surface px-2.5 text-left',
          'transition-colors duration-fast ease-out hover:bg-surface-2',
          open && 'bg-surface-2',
        )}
      >
        <LogoMark size={28} decorative className="shrink-0" />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="wordmark text-[0.6875rem] leading-4 text-ink-muted">REDXORIA</span>
          <span className={cn('truncate text-base font-bold leading-5', company ? 'text-ink' : 'text-ink-2')}>
            {company ?? (admin ? 'Elija un negocio' : 'Sin negocio')}
          </span>
        </span>
        <ChevronsUpDown size={16} aria-hidden="true" className="shrink-0 text-ink-muted group-hover:text-ink-2" />
      </button>

      {open ? (
        <div
          ref={menu}
          id={menuId}
          role="menu"
          aria-label="Espacio de trabajo"
          onKeyDown={onMenuKey}
          className="menu-in absolute left-0 top-full z-50 mt-2 w-66 max-w-[calc(100vw-1.5rem)] rounded-lg border border-line bg-surface p-1.5 shadow-pop"
        >
          <div className="px-3 pb-3 pt-2" role="presentation">
            <p className="truncate font-semibold text-ink">{name}</p>
            {data.usuario.nombre ? <p className="truncate text-small text-ink-2">{data.usuario.correo}</p> : null}
            <p className="mt-1.5 text-eyebrow font-semibold uppercase text-brand-fg">{roleLabel(data)}</p>
          </div>

          {admin ? (
            <div role="group" aria-labelledby={`${menuId}-admin`} className="border-t border-line pt-1.5">
              <p id={`${menuId}-admin`} className="eyebrow px-3 pb-1 pt-1.5" role="presentation">
                Administración
              </p>
              <Link
                to="/clientes"
                role="menuitem"
                tabIndex={-1}
                onClick={() => {
                  close(false);
                  onNavigate?.();
                }}
                className={ITEM}
              >
                <Building2 size={18} aria-hidden="true" />
                Panel de negocios
              </Link>
              {company ? (
                <p className="flex min-h-touch items-center gap-3 px-3 text-small text-ink-2" role="presentation">
                  <Eye size={18} aria-hidden="true" className="shrink-0 text-ink-muted" />
                  <span className="min-w-0 truncate">
                    Viendo como: <span className="font-semibold text-ink">{company}</span>
                  </span>
                </p>
              ) : null}
            </div>
          ) : null}

          <div role="group" aria-labelledby={`${menuId}-tema`} className="mt-1.5 border-t border-line pt-1.5">
            <p id={`${menuId}-tema`} className="eyebrow px-3 pb-1 pt-1.5" role="presentation">
              Tema
            </p>
            {THEME_ORDER.map((pref) => {
              const Icon = THEME_ICONS[pref];
              const checked = theme === pref;
              return (
                <button
                  key={pref}
                  type="button"
                  role="menuitemradio"
                  aria-checked={checked}
                  tabIndex={-1}
                  onClick={() => chooseTheme(pref)}
                  className={cn(ITEM, checked && 'text-ink')}
                >
                  <Icon size={18} aria-hidden="true" />
                  <span className="flex-1">{THEME_LABELS[pref]}</span>
                  {checked ? <Check size={16} aria-hidden="true" className="text-brand-fg" /> : null}
                </button>
              );
            })}
          </div>

          <div className="mt-1.5 border-t border-line pt-1.5" role="presentation">
            <button
              type="button"
              role="menuitem"
              tabIndex={-1}
              aria-disabled={leaving || undefined}
              onClick={() => {
                if (leaving) return;
                setLeaving(true);
                void logout();
              }}
              className={cn(ITEM, leaving && 'opacity-60')}
            >
              <LogOut size={18} aria-hidden="true" />
              {leaving ? 'Cerrando sesión…' : 'Cerrar sesión'}
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

/** Variante compacta para la barra superior móvil: solo lectura (el menú vive en el cajón). */
export function WorkspaceBadge() {
  const session = useSession();
  const company = session.data?.cliente_activo?.nombre ?? null;
  return (
    <div className="flex min-w-0 flex-1 items-center gap-2.5">
      <LogoMark size={24} decorative className="shrink-0" />
      <div className="hidden min-w-0 flex-col min-[400px]:flex">
        <span className="wordmark text-[0.6875rem] leading-4 text-ink-muted">REDXORIA</span>
        {company ? <span className="truncate text-[0.9375rem] font-bold leading-5 text-ink">{company}</span> : null}
      </div>
    </div>
  );
}
