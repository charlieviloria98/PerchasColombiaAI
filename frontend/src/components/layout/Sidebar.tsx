import { NavLink } from 'react-router-dom';
import { usePendingApprovalCount } from '../../api/approvals';
import { useHealth, useSettings } from '../../api/hooks';
import { cn, formatDateTime } from '../../lib/format';
import { Logo } from '../ui/Logo';
import { isAdmin, useSession } from '../../api/auth';
import { navGroupsFor } from './nav';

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
  const session = useSession();
  const groups = navGroupsFor(isAdmin(session.data, session.error));

  return (
    <div className="flex h-full flex-col bg-sidebar">
      <div className="px-5 pb-4 pt-5">
        <Logo />
      </div>

      <nav aria-label="Principal" className="flex-1 overflow-y-auto px-3 pb-3">
        {groups.map((group) => (
          <div key={group.label} className="mb-3 last:mb-0">
            <p className="eyebrow px-3 pb-1.5 pt-3" id={`nav-${group.label}`}>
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
                        'relative flex min-h-touch items-center gap-3 rounded-md px-3 text-[0.96875rem] font-medium',
                        'transition-[background-color,color,box-shadow] duration-fast ease-out',
                        isActive
                          ? 'bg-surface font-semibold text-primary shadow-card'
                          : 'text-ink-2 hover:bg-[color-mix(in_srgb,var(--color-surface)_60%,transparent)] hover:text-ink',
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive ? (
                          <span aria-hidden="true" className="absolute inset-y-2.5 left-0 w-[3px] rounded-full bg-primary" />
                        ) : null}
                        <Icon size={19} strokeWidth={isActive ? 2.1 : 1.8} aria-hidden="true" className="shrink-0" />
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

      <div className="mx-3 mb-3 rounded-md border border-line bg-[color-mix(in_srgb,var(--color-surface)_55%,transparent)] px-3 py-2.5 text-small leading-5 text-ink-muted">
        <p>Versión {version ?? 'sin datos'}</p>
        <p>Último respaldo: {backup ? formatDateTime(backup) : 'sin información'}</p>
      </div>
    </div>
  );
}
