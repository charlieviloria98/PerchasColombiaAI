import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Bell, ClipboardCheck, Menu, Monitor, Moon, Sun } from 'lucide-react';
import { usePendingApprovalCount } from '../../api/approvals';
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
      to="/notificaciones"
      className="inline-flex min-h-touch items-center gap-1.5 rounded-md px-2 text-small font-semibold text-ink hover:bg-surface-3"
      aria-label={`Notificaciones: ${count === undefined ? 'sin datos' : text}`}
    >
      <Bell size={20} aria-hidden="true" />
      {count !== undefined ? <span className={cn('hidden md:inline', count > 0 && 'text-accent')}>{text}</span> : null}
    </Link>
  );
}

/** Contador "Por aprobar" siempre visible en la cabecera (texto, no solo color). */
function PendingChip() {
  const pending = usePendingApprovalCount();
  return (
    <Link
      to="/aprobaciones"
      data-testid="header-pending"
      className={cn(
        'inline-flex min-h-touch items-center gap-1.5 rounded-md px-2 text-small font-semibold hover:bg-surface-3',
        pending > 0 ? 'text-accent' : 'text-ink-2',
      )}
      aria-label={pending > 0 ? `Por aprobar: ${pending}` : 'Por aprobar: nada pendiente'}
    >
      <ClipboardCheck size={20} aria-hidden="true" />
      <span className="hidden sm:inline">{pending > 0 ? `Por aprobar: ${pending}` : 'Por aprobar: 0'}</span>
      {pending > 0 ? <span className="sm:hidden">{pending}</span> : null}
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
      <PendingChip />
      <NotificationBell />
      <ThemeToggle />
      <AutomationToggle />
    </header>
  );
}
