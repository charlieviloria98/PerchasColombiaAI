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
import { UserMenu } from './UserMenu';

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
  const text = count === undefined ? 'Notificaciones' : count === 0 ? 'Sin nuevas' : count === 1 ? '1 nueva' : `${count} nuevas`;
  return (
    <Link
      to="/notificaciones"
      className="relative inline-flex min-h-touch items-center gap-2 rounded-full px-3 text-small font-semibold text-ink-2 transition-colors duration-fast hover:bg-surface-3 hover:text-ink"
      aria-label={`Notificaciones: ${count === undefined ? 'sin datos' : text}`}
    >
      <Bell size={19} aria-hidden="true" />
      {count !== undefined && count > 0 ? (
        <span
          aria-hidden="true"
          className="absolute left-[1.55rem] top-2.5 h-2 w-2 rounded-full bg-accent ring-2 ring-[var(--color-bg)] md:hidden"
        />
      ) : null}
      {count !== undefined ? (
        <span
          className={cn(
            'hidden md:inline-flex',
            count > 0 && 'items-center rounded-full bg-accent-soft px-2 py-0.5 text-chip text-accent',
          )}
        >
          {text}
        </span>
      ) : null}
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
        'inline-flex min-h-touch items-center gap-2 rounded-full px-3 text-small font-semibold transition-colors duration-fast hover:bg-surface-3',
        pending > 0 ? 'text-accent' : 'text-ink-2 hover:text-ink',
      )}
    >
      <ClipboardCheck size={19} aria-hidden="true" />
      <span>
        <span className="max-sm:sr-only">Por aprobar: </span>
        {pending}
      </span>
    </Link>
  );
}

export interface TopbarProps {
  simulator: boolean;
  drawerOpen: boolean;
  onOpenMenu: () => void;
  /** `false` si no hay un cliente con datos a la vista: se ocultan los indicadores operativos. */
  operational?: boolean;
}

/** Barra superior: menú (móvil), título, salud, notificaciones, tema, automatización y cuenta. */
export function Topbar({ simulator, drawerOpen, onOpenMenu, operational = true }: TopbarProps) {
  const { pathname } = useLocation();
  return (
    <header
      className={cn(
        'sticky z-40 flex h-16 items-center gap-1 border-b border-line bg-[color-mix(in_srgb,var(--color-bg)_86%,transparent)] px-3 backdrop-blur-md sm:gap-1.5 sm:px-4 lg:px-8',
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
      {operational ? (
        <>
          <SystemHealthMenu />
          <PendingChip />
          <NotificationBell />
        </>
      ) : null}
      {/* En pantallas angostas el tema se cambia desde el menú de la cuenta (evita desbordar 360 px). */}
      <div className="max-sm:hidden">
        <ThemeToggle />
      </div>
      {operational ? <AutomationToggle /> : null}
      <UserMenu />
    </header>
  );
}
