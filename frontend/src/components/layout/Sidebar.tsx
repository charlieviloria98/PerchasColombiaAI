import { NavLink } from 'react-router-dom';
import { usePendingApprovalCount } from '../../api/approvals';
import { useHealth, useSettings } from '../../api/hooks';
import { cn, formatDateTime } from '../../lib/format';
import { WorkspaceSwitcher } from './WorkspaceSwitcher';
import { isAdmin, useSession } from '../../api/auth';
import { navGroupsFor } from './nav';

/**
 * Contenido del menú lateral (docs/DISENO-REDXORIA.md 7): selector «REDXORIA + empresa», grupos con
 * ítems de 44 px (activo: capa roja translúcida, icono y barra de 2 px en el rojo de marca,
 * aria-current="page") y pie con versión y respaldo. Fijo en escritorio y dentro del cajón en móvil.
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
      <div className="px-3 pb-3 pt-3">
        <WorkspaceSwitcher onNavigate={onNavigate} />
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
                        'relative flex min-h-touch items-center gap-3 rounded-md px-3 text-[0.9375rem] font-medium',
                        'transition-[background-color,color] duration-fast ease-out',
                        isActive ? 'bg-overlay-selected text-ink' : 'text-ink-2 hover:bg-overlay-hover hover:text-ink',
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive ? (
                          <span aria-hidden="true" className="nav-bar-in absolute inset-y-2.5 left-0 w-0.5 rounded-full bg-brand" />
                        ) : null}
                        <Icon
                          size={18}
                          strokeWidth={1.75}
                          aria-hidden="true"
                          className={cn('shrink-0', isActive ? 'text-brand' : 'text-ink-muted')}
                        />
                        <span>{label}</span>
                        {path === '/aprobaciones' && pending > 0 ? (
                          <>
                            <span
                              aria-hidden="true"
                              data-testid="approvals-badge"
                              className="num ml-auto inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-primary-soft px-1.5 text-chip font-semibold text-brand-fg"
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

      <div className="mx-3 mb-3 rounded-md border border-line bg-surface-2 px-3 py-2.5 text-small leading-5 text-ink-muted">
        <p>Versión {version ?? 'sin datos'}</p>
        <p>Último respaldo: {backup ? formatDateTime(backup) : 'sin información'}</p>
      </div>
    </div>
  );
}
