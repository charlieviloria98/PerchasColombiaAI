import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Bell, Menu, Monitor, Moon, Sun } from 'lucide-react';
import { useResource } from '../../api/hooks';
import { applyTheme, nextTheme, readStoredTheme, storeTheme, THEME_LABELS } from '../../lib/theme';
import type { ThemePreference } from '../../lib/theme';
import { cn } from '../../lib/format';
import { IconButton } from '../ui/Button';
import { AutomationToggle } from './AutomationToggle';
import { titleForPath } from './nav';
import { SystemHealthMenu } from './SystemHealth';

const THEME_ICONS = { system: Monitor, light: Sun, dark: Moon } as const;

export function ThemeToggle() {
  const [pref, setPref] = useState<ThemePreference>(readStoredTheme);
  const Icon = THEME_ICONS[pref];
  const next = nextTheme(pref);
  return (
    <IconButton
      label={`Tema: ${THEME_LABELS[pref]}. Cambiar a ${THEME_LABELS[next].toLowerCase()}`}
      onClick={() => {
        setPref(next);
        storeTheme(next);
        applyTheme(next);
      }}
    >
      <Icon size={20} aria-hidden="true" />
    </IconButton>
  );
}

/** Campana con contador en texto ("3 nuevas"), no solo punto. */
function NotificationBell() {
  const q = useResource<{ count: number }>('notifications', '/api/notifications/unread');
  const count = q.data?.count;
  const text = count === undefined ? 'Notificaciones' : count === 0 ? 'Sin nuevas' : `${count} nuevas`;
  return (
    <Link
      to="/configuracion/notificaciones"
      className="inline-flex min-h-touch items-center gap-1.5 rounded-md px-2 text-small font-semibold text-ink hover:bg-surface-3"
      aria-label={`Notificaciones: ${count === undefined ? 'sin datos' : text}`}
    >
      <Bell size={20} aria-hidden="true" />
      {count !== undefined ? <span className={cn('hidden md:inline', count > 0 && 'text-accent')}>{text}</span> : null}
    </Link>
  );
}

export interface TopbarProps {
  simulator: boolean;
  drawerOpen: boolean;
  onOpenMenu: () => void;
}

/** Barra superior: menú (móvil), título de pantalla, salud, notificaciones, tema y automatización. */
export function Topbar({ simulator, drawerOpen, onOpenMenu }: TopbarProps) {
  const { pathname } = useLocation();
  return (
    <header
      className={cn(
        'sticky z-40 flex h-14 items-center gap-2 border-b border-line bg-surface px-3 sm:px-4',
        simulator ? 'top-9' : 'top-0',
      )}
    >
      <IconButton
        label="Abrir menú"
        className="lg:hidden"
        aria-expanded={drawerOpen}
        aria-controls="menu-cajon"
        aria-haspopup="dialog"
        onClick={onOpenMenu}
      >
        <Menu size={20} aria-hidden="true" />
      </IconButton>
      <p className="min-w-0 flex-1 truncate font-display text-h3 font-semibold text-ink lg:hidden">{titleForPath(pathname)}</p>
      <div className="hidden flex-1 lg:block" />
      <SystemHealthMenu />
      <NotificationBell />
      <ThemeToggle />
      <AutomationToggle />
    </header>
  );
}
