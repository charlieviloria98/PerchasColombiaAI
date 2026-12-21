import { NavLink, Navigate, Route, Routes } from 'react-router-dom';
import { PageHeader } from '../components/ui/PageParts';
import { cn } from '../lib/format';
import { Informes } from './analitica/Informes';
import { Metricas } from './analitica/Metricas';
import { Propuestas } from './analitica/Propuestas';
import { Recomendaciones } from './analitica/Recomendaciones';
import { RegistroManual } from './analitica/RegistroManual';

const TABS = [
  { path: 'metricas', label: 'Métricas', element: <Metricas /> },
  { path: 'informes', label: 'Informes', element: <Informes /> },
  { path: 'recomendaciones', label: 'Recomendaciones de la IA', element: <Recomendaciones /> },
  { path: 'propuestas', label: 'Propuestas', element: <Propuestas /> },
  { path: 'registro-manual', label: 'Registro manual', element: <RegistroManual /> },
];

/** Analítica (Fase 7b): métricas, informes, recomendaciones, propuestas y registro manual. */
export default function Analitica() {
  return (
    <>
      <PageHeader eyebrow="Rendimiento"
        title="Analítica"
        description="Qué funciona y qué no, con cifras reales o marcadas como simuladas. Las recomendaciones son ideas para probar, no órdenes."
      />
      <nav aria-label="Secciones de analítica" className="mb-6">
        <ul className="flex flex-col gap-1 sm:flex-row sm:flex-wrap sm:gap-6 sm:border-b sm:border-line">
          {TABS.map((t) => (
            <li key={t.path}>
              <NavLink
                to={`/analitica/${t.path}`}
                className={({ isActive }) =>
                  cn(
                    '-mb-px flex min-h-touch items-center rounded-md px-4 text-base font-semibold transition-colors duration-fast sm:rounded-none sm:border-b-2 sm:px-0.5',
                    isActive ? 'bg-overlay-selected text-ink sm:border-brand sm:bg-transparent' : 'text-ink-2 hover:bg-overlay-hover hover:text-ink sm:border-transparent sm:hover:border-line-strong sm:hover:bg-transparent',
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
        <Route index element={<Navigate to="metricas" replace />} />
        {TABS.map((t) => (
          <Route key={t.path} path={t.path} element={t.element} />
        ))}
        <Route path="*" element={<Navigate to="metricas" replace />} />
      </Routes>
    </>
  );
}
