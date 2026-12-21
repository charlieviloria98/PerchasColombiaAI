import { NavLink, Navigate, Route, Routes } from 'react-router-dom';
import { PageHeader } from '../components/ui/PageParts';
import { cn } from '../lib/format';
import { AiTab, ApprovalTab, BudgetTab, MasterDocTab } from './configuracion/Tabs';

const TABS = [
  { path: 'ia', label: 'IA', element: <AiTab /> },
  { path: 'presupuesto', label: 'Presupuesto de publicidad', element: <BudgetTab /> },
  { path: 'documento', label: 'Documento maestro', element: <MasterDocTab /> },
  { path: 'aprobacion', label: 'Aprobación', element: <ApprovalTab /> },
];

// Secciones que pasaron a pantalla propia (se conservan los enlaces antiguos).
const MOVED = [
  { path: 'respaldos', to: '/respaldos' },
  { path: 'competencia', to: '/competidores' },
  { path: 'informes', to: '/analitica/informes' },
  { path: 'notificaciones', to: '/notificaciones' },
];

/** Configuración con pestañas por ruta (/configuracion/:pestaña). En móvil es una lista de secciones. */
export default function Configuracion() {
  return (
    <>
      <PageHeader eyebrow="Sistema" title="Configuración" description="Ajustes de la IA, del presupuesto, del documento maestro y de la aprobación de publicaciones." />
      <nav aria-label="Secciones de configuración" className="mb-6">
        <ul className="flex flex-col gap-1 sm:flex-row sm:flex-wrap sm:gap-6 sm:border-b sm:border-line">
          {TABS.map((t) => (
            <li key={t.path}>
              <NavLink
                to={`/configuracion/${t.path}`}
                className={({ isActive }) =>
                  cn(
                    '-mb-px flex min-h-touch items-center rounded-md px-4 text-base font-semibold transition-colors duration-fast sm:rounded-none sm:border-b-2 sm:px-0.5',
                    isActive
                      ? 'bg-overlay-selected text-ink sm:border-brand sm:bg-transparent'
                      : 'text-ink-2 hover:bg-overlay-hover hover:text-ink sm:border-transparent sm:hover:border-line-strong sm:hover:bg-transparent',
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
        {MOVED.map((m) => (
          <Route key={m.path} path={m.path} element={<Navigate to={m.to} replace />} />
        ))}
        <Route path="*" element={<Navigate to="ia" replace />} />
      </Routes>
    </>
  );
}
