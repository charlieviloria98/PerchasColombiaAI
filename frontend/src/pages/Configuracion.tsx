import { NavLink, Navigate, Route, Routes } from 'react-router-dom';
import { PageHeader } from '../components/ui/PageParts';
import { cn } from '../lib/format';
import { AiTab, BackupsTab, BudgetTab, CompetitorsTab, MasterDocTab, NotificationsTab, ReportsTab } from './configuracion/Tabs';

const TABS = [
  { path: 'ia', label: 'IA', element: <AiTab /> },
  { path: 'presupuesto', label: 'Presupuesto de publicidad', element: <BudgetTab /> },
  { path: 'documento', label: 'Documento maestro', element: <MasterDocTab /> },
  { path: 'respaldos', label: 'Respaldos', element: <BackupsTab /> },
  { path: 'competencia', label: 'Competencia', element: <CompetitorsTab /> },
  { path: 'informes', label: 'Informes', element: <ReportsTab /> },
  { path: 'notificaciones', label: 'Notificaciones', element: <NotificationsTab /> },
];

/** Configuración con pestañas por ruta (/configuracion/:pestaña). En móvil es una lista de secciones. */
export default function Configuracion() {
  return (
    <>
      <PageHeader title="Configuración" description="Ajustes de la IA, del presupuesto, de los respaldos y de los avisos." />
      <nav aria-label="Secciones de configuración" className="mb-6">
        <ul className="flex flex-col gap-1 sm:flex-row sm:flex-wrap sm:gap-1 sm:border-b sm:border-line">
          {TABS.map((t) => (
            <li key={t.path}>
              <NavLink
                to={`/configuracion/${t.path}`}
                className={({ isActive }) =>
                  cn(
                    'flex min-h-touch items-center rounded-md px-4 text-base font-semibold sm:rounded-b-none sm:border-b-[3px]',
                    isActive
                      ? 'bg-primary-soft text-primary sm:border-primary'
                      : 'text-ink-2 hover:bg-surface-3 sm:border-transparent',
                  )
                }
              >
                {t.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <Routes>
        <Route index element={<Navigate to="ia" replace />} />
        {TABS.map((t) => (
          <Route key={t.path} path={t.path} element={t.element} />
        ))}
        <Route path="*" element={<Navigate to="ia" replace />} />
      </Routes>
    </>
  );
}
