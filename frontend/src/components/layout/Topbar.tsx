import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell, ClipboardCheck, Menu, Monitor, Moon, Search, Sun } from 'lucide-react';
import { usePendingApprovalCount } from '../../api/approvals';
import { useResource } from '../../api/hooks';
import { nextTheme, readStoredTheme, setTheme, THEME_LABELS } from '../../lib/theme';
import type { ThemePreference } from '../../lib/theme';
import { cn } from '../../lib/format';
import { IconButton } from '../ui/Button';
import { AutomationToggle } from './AutomationToggle';
import { SystemHealthMenu } from './SystemHealth';
import { UserMenu } from './UserMenu';
import { WorkspaceBadge } from './WorkspaceSwitcher';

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
        setTheme(next);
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
      className="relative inline-flex min-h-touch min-w-touch items-center justify-center gap-2 rounded-full px-2.5 text-small font-semibold text-ink-2 transition-colors duration-fast hover:bg-overlay-hover hover:text-ink sm:px-3"
      aria-label={`Notificaciones: ${count === undefined ? 'sin datos' : text}`}
    >
      <Bell size={19} aria-hidden="true" />
      {count !== undefined && count > 0 ? (
        <span
          aria-hidden="true"
          className="absolute right-2.5 top-2.5 h-2 w-2 rounded-full bg-brand ring-2 ring-[var(--color-bg)] md:hidden"
        />
      ) : null}
      {count !== undefined ? (
        <span
          className={cn(
            'hidden md:inline-flex',
            count > 0 && 'num items-center rounded-full bg-primary-soft px-2 py-0.5 text-chip text-brand-fg',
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
        'inline-flex min-h-touch items-center gap-2 rounded-full px-2.5 text-small font-semibold transition-colors duration-fast hover:bg-overlay-hover sm:px-3',
        pending > 0 ? 'text-brand-fg' : 'text-ink-2 hover:text-ink',
      )}
    >
      <ClipboardCheck size={19} aria-hidden="true" />
      <span className="num">
        <span className="max-sm:sr-only">Por aprobar: </span>
        {pending}
      </span>
    </Link>
  );
}

/** Disparador de la paleta de comandos: lupa en móvil, campo con atajo en escritorio. */
function SearchTrigger({ onOpen }: { onOpen: () => void }) {
  const mac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform || navigator.userAgent);
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-label="Buscar"
      aria-haspopup="dialog"
      aria-keyshortcuts={mac ? 'Meta+K' : 'Control+K'}
      className={cn(
        'inline-flex min-h-touch min-w-touch shrink-0 items-center justify-center gap-2 rounded-full text-ink-2 transition-colors duration-fast ease-out hover:bg-overlay-hover hover:text-ink',
        'lg:h-9 lg:min-h-0 lg:w-64 lg:justify-start lg:rounded-md lg:border lg:border-line lg:bg-surface lg:px-3 lg:text-small lg:hover:border-line-strong lg:hover:bg-surface',
      )}
    >
      <Search size={18} aria-hidden="true" className="shrink-0" />
      <span className="hidden flex-1 text-left lg:inline">Buscar…</span>
      <kbd aria-hidden="true" className="hidden rounded-sm border border-line bg-surface-2 px-1.5 font-mono text-chip text-ink-muted lg:inline">
        {mac ? '⌘K' : 'Ctrl K'}
      </kbd>
    </button>
  );
}

export interface TopbarProps {
  simulator: boolean;
  drawerOpen: boolean;
  onOpenMenu: () => void;
  /** Abre la paleta de comandos (Cmd/Ctrl+K). */
  onOpenSearch?: () => void;
  /** `false` si no hay un cliente con datos a la vista: se ocultan los indicadores operativos. */
  operational?: boolean;
}

/**
 * Barra superior (docs/DISENO-REDXORIA.md 7.1): en móvil, menú + marca «REDXORIA / empresa»; en
 * escritorio, búsqueda (Cmd+K). Luego salud, pendientes, notificaciones, tema, automatización y cuenta.
 * El título de la página vive en el `h1` del contenido.
 */
export function Topbar({ simulator, drawerOpen, onOpenMenu, onOpenSearch, operational = true }: TopbarProps) {
  return (
    <header
      className={cn(
        'sticky z-40 flex h-14 items-center gap-0.5 border-b border-line bg-[color-mix(in_srgb,var(--color-bg)_80%,transparent)] px-2 backdrop-blur-md sm:h-16 sm:gap-1.5 sm:px-4 lg:px-8',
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
      <div className="flex min-w-0 flex-1 lg:hidden">
        <WorkspaceBadge />
      </div>
      <div className="hidden flex-1 lg:block">{onOpenSearch ? <SearchTrigger onOpen={onOpenSearch} /> : null}</div>
      {onOpenSearch ? (
        <div className="lg:hidden">
          <SearchTrigger onOpen={onOpenSearch} />
        </div>
      ) : null}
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
