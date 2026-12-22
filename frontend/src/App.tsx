import { Suspense, lazy, useSyncExternalStore } from 'react';
import type { ReactNode } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { isUnauthorized, subscribeAuth } from './api/client';
import { AdminShell } from './components/layout/AdminShell';
import { AppShell } from './components/layout/AppShell';
import { UnauthorizedScreen } from './components/layout/UnauthorizedScreen';
import { SkeletonRows } from './components/ui/Skeleton';
import Dashboard from './pages/Dashboard';

// Cada pantalla se carga bajo demanda (code splitting).
const Calendario = lazy(() => import('./pages/Calendario'));
const PorAprobar = lazy(() => import('./pages/PorAprobar'));
const Publicar = lazy(() => import('./pages/Publicar'));
const Historial = lazy(() => import('./pages/Historial'));
const Drive = lazy(() => import('./pages/Drive'));
const Campanas = lazy(() => import('./pages/Campanas'));
const Prioridades = lazy(() => import('./pages/Prioridades'));
const Estadisticas = lazy(() => import('./pages/Estadisticas'));
const Errores = lazy(() => import('./pages/Errores'));
const Redes = lazy(() => import('./pages/Redes'));
const Horarios = lazy(() => import('./pages/Horarios'));
const Control = lazy(() => import('./pages/Control'));
const Configuracion = lazy(() => import('./pages/Configuracion'));
const Conexiones = lazy(() => import('./pages/Conexiones'));
const Analitica = lazy(() => import('./pages/Analitica'));
const Competidores = lazy(() => import('./pages/Competidores'));
const FuentesAutorizadas = lazy(() => import('./pages/FuentesAutorizadas'));
const Notificaciones = lazy(() => import('./pages/Notificaciones'));
const Respaldos = lazy(() => import('./pages/Respaldos'));
const Privacidad = lazy(() => import('./pages/Privacidad'));
const Negocios = lazy(() => import('./pages/Negocios'));
const NotFound = lazy(() => import('./pages/NotFound'));

function Lazy({ children }: { children: ReactNode }) {
  return <Suspense fallback={<SkeletonRows rows={4} />}>{children}</Suspense>;
}

/**
 * Rutas del panel (DISENO.md sección 8). Si el backend responde 401 en cualquier llamada
 * (empezando por /api/auth/me), se reemplaza todo por la pantalla de marca REDXORIA y se va
 * de inmediato a /login: lo primero que ve alguien sin sesión es el inicio de sesión.
 */
export default function App() {
  const unauthorized = useSyncExternalStore(subscribeAuth, isUnauthorized, isUnauthorized);
  if (unauthorized) return <UnauthorizedScreen />;

  return (
    <Routes>
      {/* Vista exclusiva del administrador de la plataforma: su propio armazón, sin el panel de un negocio. */}
      <Route path="admin" element={<AdminShell />}>
        <Route index element={<Lazy><Negocios /></Lazy>} />
      </Route>
      {/* Dirección anterior del «Panel de negocios». */}
      <Route path="clientes" element={<Navigate to="/admin" replace />} />
      <Route element={<AppShell />}>
        <Route index element={<Dashboard />} />
        <Route path="calendario" element={<Lazy><Calendario /></Lazy>} />
        <Route path="aprobaciones" element={<Lazy><PorAprobar /></Lazy>} />
        <Route path="publicar" element={<Lazy><Publicar /></Lazy>} />
        <Route path="historial" element={<Lazy><Historial /></Lazy>} />
        <Route path="drive" element={<Lazy><Drive /></Lazy>} />
        <Route path="campanas" element={<Lazy><Campanas /></Lazy>} />
        <Route path="prioridades" element={<Lazy><Prioridades /></Lazy>} />
        <Route path="estadisticas" element={<Lazy><Estadisticas /></Lazy>} />
        <Route path="errores" element={<Lazy><Errores /></Lazy>} />
        <Route path="redes" element={<Lazy><Redes /></Lazy>} />
        <Route path="horarios" element={<Lazy><Horarios /></Lazy>} />
        <Route path="control" element={<Lazy><Control /></Lazy>} />
        <Route path="conexiones" element={<Lazy><Conexiones /></Lazy>} />
        <Route path="analitica/*" element={<Lazy><Analitica /></Lazy>} />
        <Route path="competidores" element={<Lazy><Competidores /></Lazy>} />
        <Route path="fuentes" element={<Lazy><FuentesAutorizadas /></Lazy>} />
        <Route path="notificaciones" element={<Lazy><Notificaciones /></Lazy>} />
        <Route path="respaldos" element={<Lazy><Respaldos /></Lazy>} />
        <Route path="privacidad" element={<Lazy><Privacidad /></Lazy>} />
        <Route path="configuracion/*" element={<Lazy><Configuracion /></Lazy>} />
        <Route path="*" element={<Lazy><NotFound /></Lazy>} />
      </Route>
    </Routes>
  );
}
