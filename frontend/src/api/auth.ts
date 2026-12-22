/**
 * Sesión (login con Google) y administración de clientes (login multicliente, Etapa 1).
 *
 * - `GET /api/auth/me`: quién es la persona y qué cliente está viendo.
 * - `POST /api/auth/logout`: cierra la sesión; después se navega a `/login`.
 * - `POST /api/auth/cliente-activo`: el administrador elige qué cliente ver.
 * - `/api/admin/*`: clientes, usuarios y administradores (solo administrador).
 *
 * Si `/api/auth/me` no responde con una sesión (p. ej. 404), el panel se muestra pero nunca con
 * permisos de administrador: solo la sesión confirmada da ese rol.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseQueryResult } from '@tanstack/react-query';
import { api } from './client';

export type Rol = 'admin' | 'cliente';

export interface SesionUsuario {
  correo: string;
  nombre: string | null;
  rol: Rol;
}

export interface SesionCliente {
  id: number;
  nombre: string;
  estado: 'activo' | 'suspendido';
  operativo: boolean;
  /** Motivo que dejó el administrador al suspender (si el programa lo informa). */
  motivo_suspension?: string | null;
  /** Nombre con el que lo envía el programa (backend/app/api). */
  motivo?: string | null;
}

export interface Sesion {
  usuario: SesionUsuario;
  emergencia: boolean;
  cliente_activo: SesionCliente | null;
}

export interface UsuarioAdmin {
  id: number;
  correo: string;
  nombre: string | null;
  rol: Rol;
  activo: boolean;
  ultimo_acceso: string | null;
}

export interface ClienteAdmin {
  id: number;
  nombre: string;
  estado: 'activo' | 'suspendido';
  operativo: boolean;
  usuarios: UsuarioAdmin[];
  /** Solo si el programa ya guarda el motivo de suspensión (campo presente, aunque sea null). */
  motivo_suspension?: string | null;
  /** Nombre con el que lo envía el programa (backend/app/api). */
  motivo?: string | null;
}

/** Máximo de caracteres del motivo de suspensión (docs/DISENO-REDXORIA.md 8.3). */
export const MOTIVO_MAX = 200;

/** `true` si el programa ya informa (y por tanto acepta) el motivo de suspensión. */
export function supportsSuspensionReason(data: ClientesResponse | undefined): boolean {
  return !!data?.clientes.some(
    (c) => Object.prototype.hasOwnProperty.call(c, 'motivo') || Object.prototype.hasOwnProperty.call(c, 'motivo_suspension'),
  );
}

export interface ClientesResponse {
  clientes: ClienteAdmin[];
  administradores: UsuarioAdmin[];
}

export const SESSION_KEY = ['auth', 'me'] as const;
export const CLIENTS_KEY = ['admin', 'clientes'] as const;
export const LOGIN_PATH = '/login';

export function useSession(): UseQueryResult<Sesion, Error> {
  return useQuery<Sesion, Error>({
    queryKey: SESSION_KEY,
    queryFn: () => api.get<Sesion>('/api/auth/me'),
    staleTime: 60_000,
    retry: false,
  });
}

/** `true` solo si la sesión confirma que la persona es administradora (sin sesión: nunca). */
export function isAdmin(session: Sesion | undefined, _error?: unknown): boolean {
  return session?.usuario.rol === 'admin';
}

/** Vista exclusiva del administrador de la plataforma (lista de negocios). */
export const ADMIN_PATH = '/admin';
const VIEWING_KEY = 'redxoria.viendo-como';

/**
 * El administrador de la plataforma (superadministrador o acceso de emergencia: el programa solo
 * deja entrar con rol `admin` al superadministrador) aterriza en la vista de plataforma y solo ve
 * el panel de un negocio cuando lo elige con «Entrar como administrador» en esta pestaña.
 */
export function markViewingAs(clientId: number): void {
  try {
    window.sessionStorage.setItem(VIEWING_KEY, String(clientId));
  } catch {
    /* Navegación privada sin almacenamiento: se vuelve a la vista de plataforma al recargar. */
  }
}

export function clearViewingAs(): void {
  try {
    window.sessionStorage.removeItem(VIEWING_KEY);
  } catch {
    /* Sin almacenamiento disponible: nada que borrar. */
  }
}

/** `true` si el administrador eligió en esta pestaña ver el negocio activo de la sesión. */
export function isViewingAs(session: Sesion): boolean {
  const id = session.cliente_activo?.id;
  if (id === undefined) return false;
  try {
    return window.sessionStorage.getItem(VIEWING_KEY) === String(id);
  } catch {
    return false;
  }
}

/** Navegación completa (no del router): `/login` lo sirve el programa, no el panel. */
export function goToLogin(error?: string): void {
  window.location.assign(error ? `${LOGIN_PATH}?error=${encodeURIComponent(error)}` : LOGIN_PATH);
}

export async function logout(): Promise<void> {
  try {
    await api.post<{ ok: boolean; destino: string }>('/api/auth/logout');
  } finally {
    clearViewingAs();
    goToLogin('sesion_cerrada');
  }
}

export function useSetActiveClient() {
  const qc = useQueryClient();
  return useMutation<Sesion, Error, number | null>({
    mutationFn: (clienteId) => api.post<Sesion>('/api/auth/cliente-activo', { cliente_id: clienteId }),
    onSuccess: (session) => {
      // Los datos del panel son de otro cliente: se descarta todo lo cargado.
      qc.clear();
      qc.setQueryData(SESSION_KEY, session);
    },
  });
}

export function useClients(enabled = true): UseQueryResult<ClientesResponse, Error> {
  return useQuery<ClientesResponse, Error>({
    queryKey: CLIENTS_KEY,
    queryFn: () => api.get<ClientesResponse>('/api/admin/clientes'),
    enabled,
  });
}

export const adminApi = {
  createClient: (nombre: string) => api.post<ClienteAdmin>('/api/admin/clientes', { nombre }),
  /** `motivo` solo se envía si llega con texto (el programa antiguo no lo conoce). */
  setClientState: (id: number, estado: 'activo' | 'suspendido', motivo?: string) =>
    api.patch<ClienteAdmin>(
      `/api/admin/clientes/${id}`,
      motivo && motivo.trim() ? { estado, motivo: motivo.trim().slice(0, MOTIVO_MAX) } : { estado },
    ),
  addClientUser: (id: number, correo: string, nombre?: string) =>
    api.post<UsuarioAdmin>(`/api/admin/clientes/${id}/usuarios`, { correo, nombre: nombre || null }),
  addAdmin: (correo: string, nombre?: string, codigo?: string) =>
    api.post<UsuarioAdmin>('/api/admin/administradores', { correo, nombre: nombre || null, codigo }),
  setUserActive: (id: number, activo: boolean, codigo?: string) =>
    api.patch<UsuarioAdmin>(`/api/admin/usuarios/${id}`, { activo, codigo }),
  deleteUser: (id: number, codigo?: string) => api.delete<void>(`/api/admin/usuarios/${id}`, { codigo }),
  /** Borra el cliente con todos sus datos (debe estar suspendido; pide su nombre y el código). */
  deleteClient: (id: number, nombre: string, codigo?: string) =>
    api.delete<void>(`/api/admin/clientes/${id}`, { nombre, codigo }),
};

/** Motivo de suspensión, venga con el nombre que venga. */
export function suspensionReason(c: { motivo?: string | null; motivo_suspension?: string | null } | null | undefined): string | undefined {
  return (c?.motivo ?? c?.motivo_suspension)?.trim() || undefined;
}
