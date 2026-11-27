import { NavLink } from 'react-router-dom';
import { usePendingApprovalCount } from '../../api/approvals';
import { useHealth, useSettings } from '../../api/hooks';
import { cn, formatDateTime } from '../../lib/format';
import { Logo } from '../ui/Logo';
import { NAV_GROUPS } from './nav';

/**
 * Contenido del menú lateral: logo + tira de puntada, grupos con ítems de 44 px
 * (activo: fondo primary-soft, barra de 3 px y aria-current="page") y pie con versión y respaldo.
 * Se usa fijo en escritorio y dentro del cajón en móvil.
 */
export function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const health = useHealth();
  const settings = useSettings();
  const version = health.data?.version;
  const backup = settings.data?.ultimo_respaldo;
  const pending = usePendingApprovalCount();

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-line px-4 pb-3 pt-4">
        <Logo />
        <div className="stitch-line mt-3" aria-hidden="true" />
      </div>

      <nav aria-label="Principal" className="flex-1 overflow-y-auto px-3 py-3">
        {NAV_GROUPS.map((group) => (
          <div key={group.label} className="mb-4">
            <p className="px-3 pb-1 text-small font-semibold text-ink-muted" id={`nav-${group.label}`}>
              {group.label}
            </p>
            <ul aria-labelledby={`nav-${group.label}`} className="space-y-0.5">
              {group.items.map(({ label, path, icon: Icon }) => (
                <li key={path}>
                  <NavLink
                    to={path}
                    end={path === '/'}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      cn(
                        'relative flex min-h-touch items-center gap-3 rounded-md px-3 text-base font-medium',
                        'transition-colors duration-fast ease-out',
                        isActive ? 'bg-primary-soft text-primary' : 'text-ink hover:bg-surface-3',
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive ? (
                          <span aria-hidden="true" className="absolute inset-y-1 left-0 w-[3px] rounded-full bg-primary" />
                        ) : null}
                        <Icon size={20} aria-hidden="true" className="shrink-0" />
                        <span>{label}</span>
                        {path === '/aprobaciones' && pending > 0 ? (
                          <>
                            <span
                              aria-hidden="true"
                              data-testid="approvals-badge"
                              className="ml-auto inline-flex min-w-6 items-center justify-center rounded-full bg-accent px-2 text-chip font-bold text-primary-on"
                            >
                              {pending}
                            </span>
                            <span className="sr-only">
                              , {pending === 1 ? '1 pendiente' : `${pending} pendientes`}
                            </span>
                          </>
                        ) : null}
                      </>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-line px-4 py-3 text-small text-ink-muted">
        <p>Versión {version ?? 'sin datos'}</p>
        <p>Último respaldo: {backup ? formatDateTime(backup) : 'sin información'}</p>
      </div>
    </div>
  );
}
