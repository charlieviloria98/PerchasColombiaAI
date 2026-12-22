import {
  CalendarDays,
  ClipboardCheck,
  ChartNoAxesColumn,
  FolderOpen,
  History,
  LayoutDashboard,
  ListOrdered,
  Megaphone,
  PauseCircle,
  Settings,
  Share2,
  SquarePen,
  TriangleAlert,
  Bell,
  DatabaseBackup,
  Eye,
  UserCheck,
  Plug,
  TrendingUp,
  Clock,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

export interface NavItem {
  label: string;
  path: string;
  icon: LucideIcon;
  /** Solo el administrador de la plataforma lo ve (decisión D-1 del login multicliente). */
  adminOnly?: boolean;
}
export interface NavGroup {
  label: string;
  items: NavItem[];
}

/**
 * Mapa de navegación del panel de un negocio (DISENO.md sección 8). La administración de la
 * plataforma (negocios, administradores, login con Google) vive aparte, en `/admin` (AdminShell).
 */
export const NAV_GROUPS: NavGroup[] = [
  {
    label: 'Hoy',
    items: [
      { label: 'Dashboard', path: '/', icon: LayoutDashboard },
      { label: 'Por aprobar', path: '/aprobaciones', icon: ClipboardCheck },
      { label: 'Calendario', path: '/calendario', icon: CalendarDays },
      { label: 'Publicación manual', path: '/publicar', icon: SquarePen },
    ],
  },
  {
    label: 'Contenido',
    items: [
      { label: 'Historial', path: '/historial', icon: History },
      { label: 'Explorador de Drive', path: '/drive', icon: FolderOpen },
      { label: 'Campañas', path: '/campanas', icon: Megaphone },
      { label: 'Prioridades y reglas', path: '/prioridades', icon: ListOrdered },
      { label: 'Competidores', path: '/competidores', icon: Eye },
      { label: 'Fuentes autorizadas', path: '/fuentes', icon: UserCheck },
    ],
  },
  {
    label: 'Rendimiento',
    items: [
      { label: 'Analítica', path: '/analitica', icon: TrendingUp },
      { label: 'Estadísticas', path: '/estadisticas', icon: ChartNoAxesColumn },
      { label: 'Registro de errores', path: '/errores', icon: TriangleAlert },
    ],
  },
  {
    label: 'Sistema',
    items: [
      { label: 'Conexiones', path: '/conexiones', icon: Plug, adminOnly: true },
      { label: 'Redes sociales', path: '/redes', icon: Share2 },
      { label: 'Horarios y frecuencia', path: '/horarios', icon: Clock },
      { label: 'Control de automatización', path: '/control', icon: PauseCircle },
      { label: 'Notificaciones', path: '/notificaciones', icon: Bell },
      { label: 'Respaldos', path: '/respaldos', icon: DatabaseBackup, adminOnly: true },
      { label: 'Configuración', path: '/configuracion', icon: Settings },
    ],
  },
];

/** Menú visible según el rol: el usuario cliente no ve lo exclusivo del administrador. */
export function navGroupsFor(admin: boolean): NavGroup[] {
  return NAV_GROUPS.map((g) => ({ ...g, items: g.items.filter((i) => admin || !i.adminOnly) })).filter(
    (g) => g.items.length > 0,
  );
}

export function titleForPath(pathname: string): string {
  const all = NAV_GROUPS.flatMap((g) => g.items);
  const exact = all.find((i) => i.path === pathname);
  if (exact) return exact.label;
  const prefix = all.find((i) => i.path !== '/' && pathname.startsWith(i.path));
  if (pathname === '/privacidad') return 'Política de privacidad';
  return prefix?.label ?? 'REDXORIA';
}
