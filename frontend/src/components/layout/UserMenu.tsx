import { useEffect, useId, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Building2, LogOut, Monitor, Moon, Sun } from 'lucide-react';
import { logout, useSession } from '../../api/auth';
import type { Sesion } from '../../api/auth';
import { cn } from '../../lib/format';
import { nextTheme, readStoredTheme, setTheme, THEME_LABELS } from '../../lib/theme';
import type { ThemePreference } from '../../lib/theme';

const THEME_ICONS = { system: Monitor, light: Sun, dark: Moon } as const;

function initials(session: Sesion): string {
  const base = session.usuario.nombre?.trim() || session.usuario.correo;
  const parts = base.split(/[\s@._-]+/).filter(Boolean);
  const letters = (parts[0]?.[0] ?? '') + (parts.length > 1 ? (parts[1]?.[0] ?? '') : '');
  return (letters || '?').toUpperCase();
}

function roleLabel(session: Sesion): string {
  if (session.emergencia) return 'Acceso de emergencia (administrador)';
  return session.usuario.rol === 'admin' ? 'Administrador de la plataforma' : 'Cliente';
}

/**
 * Menú de la persona (barra superior): quién inició sesión, su rol y «Cerrar sesión».
 * Botón con aria-expanded; se cierra con Escape, al hacer clic fuera o al elegir una opción.
 */
export function UserMenu() {
  const session = useSession();
  const [open, setOpen] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [theme, setThemeState] = useState<ThemePreference>(readStoredTheme);
  const ThemeIcon = THEME_ICONS[theme];
  const wrapper = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menuId = useId();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        button.current?.focus();
      }
    };
    const onClick = (e: MouseEvent) => {
      if (wrapper.current && !wrapper.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onClick);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onClick);
    };
  }, [open]);

  const data = session.data;
  if (!data) return null;
  const name = data.usuario.nombre || data.usuario.correo;

  return (
    <div ref={wrapper} className="relative">
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => setOpen((v) => !v)}
        className="inline-flex min-h-touch min-w-touch items-center justify-center rounded-full px-1 transition-colors duration-fast hover:bg-overlay-hover"
      >
        <span
          aria-hidden="true"
          className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-line bg-surface-3 text-chip font-semibold text-ink"
        >
          {initials(data)}
        </span>
        <span className="sr-only">Cuenta: {name}</span>
      </button>
      {open ? (
        <div
          id={menuId}
          className="menu-in absolute right-0 top-full z-50 mt-2 w-72 max-w-[calc(100vw-1rem)] rounded-lg border border-line bg-surface p-1.5 shadow-pop"
        >
          <div className="border-b border-line px-3 pb-3 pt-2">
            <p className="truncate font-semibold text-ink">{name}</p>
            {data.usuario.nombre ? <p className="truncate text-small text-ink-2">{data.usuario.correo}</p> : null}
            <p className="mt-1.5 text-eyebrow font-semibold uppercase text-brand-fg">{roleLabel(data)}</p>
            {data.cliente_activo ? (
              <p className="mt-1 text-small text-ink-2">Panel de: {data.cliente_activo.nombre}</p>
            ) : null}
          </div>
          <ul className="pt-1">
            {data.usuario.rol === 'admin' ? (
              <li>
                <Link
                  to="/clientes"
                  onClick={() => setOpen(false)}
                  className="flex min-h-touch items-center gap-3 rounded-md px-3 text-base font-medium text-ink-2 hover:bg-overlay-hover hover:text-ink"
                >
                  <Building2 size={18} aria-hidden="true" />
                  Panel de negocios
                </Link>
              </li>
            ) : null}
            <li className="sm:hidden">
              <button
                type="button"
                onClick={() => {
                  const next = nextTheme(theme);
                  setThemeState(next);
                  setTheme(next);
                }}
                className="flex min-h-touch w-full items-center gap-3 rounded-md px-3 text-left text-base font-medium text-ink-2 hover:bg-overlay-hover hover:text-ink"
              >
                <ThemeIcon size={18} aria-hidden="true" />
                Tema: {THEME_LABELS[theme]}
              </button>
            </li>
            <li>
              <button
                type="button"
                disabled={leaving}
                onClick={() => {
                  setLeaving(true);
                  void logout();
                }}
                className={cn(
                  'flex min-h-touch w-full items-center gap-3 rounded-md px-3 text-left text-base font-medium text-ink-2 hover:bg-overlay-hover hover:text-ink',
                  leaving && 'opacity-60',
                )}
              >
                <LogOut size={18} aria-hidden="true" />
                {leaving ? 'Cerrando sesión…' : 'Cerrar sesión'}
              </button>
            </li>
          </ul>
        </div>
      ) : null}
    </div>
  );
}
