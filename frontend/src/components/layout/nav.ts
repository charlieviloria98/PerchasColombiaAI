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
  Clock,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

export interface NavItem {
  label: string;
  path: string;
  icon: LucideIcon;
}
export interface NavGroup {
  label: string;
  items: NavItem[];
}

/** Mapa de navegación (DISENO.md sección 8). */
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
      { label: 'Prioridades comerciales', path: '/prioridades', icon: ListOrdered },
    ],
  },
  {
    label: 'Rendimiento',
    items: [
      { label: 'Estadísticas', path: '/estadisticas', icon: ChartNoAxesColumn },
      { label: 'Registro de errores', path: '/errores', icon: TriangleAlert },
    ],
  },
  {
    label: 'Sistema',
    items: [
      { label: 'Redes sociales', path: '/redes', icon: Share2 },
      { label: 'Horarios y frecuencia', path: '/horarios', icon: Clock },
      { label: 'Control de automatización', path: '/control', icon: PauseCircle },
      { label: 'Configuración', path: '/configuracion', icon: Settings },
    ],
  },
];

export function titleForPath(pathname: string): string {
  const all = NAV_GROUPS.flatMap((g) => g.items);
  const exact = all.find((i) => i.path === pathname);
  if (exact) return exact.label;
  const prefix = all.find((i) => i.path !== '/' && pathname.startsWith(i.path));
  return prefix?.label ?? 'Perchas Colombia AI';
}
