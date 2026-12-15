/**
 * Sesión (login con Google) y administración de clientes (login multicliente, Etapa 1).
 *
 * - `GET /api/auth/me`: quién es la persona y qué cliente está viendo.
 * - `POST /api/auth/logout`: cierra la sesión; después se navega a `/login`.
 * - `POST /api/auth/cliente-activo`: el administrador elige qué cliente ver.
 * - `/api/admin/*`: clientes, usuarios y administradores (solo administrador).
 *
 * Si el programa todavía no ofrece `/api/auth/me` (404) el panel se comporta como antes.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseQueryResult } from '@tanstack/react-query';
import { ApiError, api } from './client';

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

/** `true` si la persona es administradora (o si el programa aún no informa la sesión: como antes). */
export function isAdmin(session: Sesion | undefined, error?: unknown): boolean {
  if (session) return session.usuario.rol === 'admin';
  return error instanceof ApiError && error.status === 404;
}

/** Navegación completa (no del router): `/login` lo sirve el programa, no el panel. */
export function goToLogin(error?: string): void {
  window.location.assign(error ? `${LOGIN_PATH}?error=${encodeURIComponent(error)}` : LOGIN_PATH);
}

export async function logout(): Promise<void> {
  try {
    await api.post<{ ok: boolean; destino: string }>('/api/auth/logout');
  } finally {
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
  setClientState: (id: number, estado: 'activo' | 'suspendido') =>
    api.patch<ClienteAdmin>(`/api/admin/clientes/${id}`, { estado }),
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
