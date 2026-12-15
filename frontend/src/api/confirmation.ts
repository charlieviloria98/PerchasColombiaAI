/**
 * Código de confirmación para acciones críticas (F7-04 / P-31).
 *
 * ÚNICO módulo que conoce la ruta: `POST /api/confirmation/request {accion}` ->
 * `{expira_en_segundos, donde}` (backend/app/api/confirmation.py). El código NO viaja en la
 * respuesta: el programa lo muestra en la ventana del lanzador y la persona lo escribe aquí. Después
 * se envía como `codigo` en el cuerpo de la acción (p. ej. POST /api/approvals/desactivar).
 * Si el programa no tiene el servicio instalado responde 404 y las acciones siguen sin código.
 */
import { ApiError, api } from './client';

export const REQUEST_PATH = '/api/confirmation/request';

/** Acciones críticas conocidas (el nombre coincide con el que usa el backend). */
export type CriticalAction =
  | 'desactivar_aprobacion'
  | 'restaurar_respaldo'
  | 'reanudar_automatizacion'
  | 'cambiar_limites'
  | 'cambiar_horarios'
  | 'activar_modo_real'
  | 'publicar_ahora'
  | 'desconectar_cuenta'
  | 'guardar_credenciales'
  | 'cambiar_cuenta_publicacion'
  | 'respaldo_destino_externo'
  | 'registrar_fuente'
  | 'subir_presupuesto_fuentes'
  | 'gestionar_administradores'
  | 'borrar_cliente';

/** Texto para el título del diálogo ("¿Confirmar: reanudar la automatización?"). */
export const ACTION_LABELS: Record<CriticalAction, string> = {
  desactivar_aprobacion: 'desactivar la aprobación por publicación',
  restaurar_respaldo: 'restaurar un respaldo',
  reanudar_automatizacion: 'reanudar la automatización',
  cambiar_limites: 'cambiar los límites de publicación',
  cambiar_horarios: 'cambiar los horarios de publicación',
  activar_modo_real: 'activar el modo real',
  publicar_ahora: 'publicar ahora',
  desconectar_cuenta: 'desconectar una cuenta',
  guardar_credenciales: 'guardar una clave o credencial',
  cambiar_cuenta_publicacion: 'cambiar la cuenta donde se publica',
  respaldo_destino_externo: 'guardar el respaldo fuera de la carpeta de Perchas',
  registrar_fuente: 'registrar una fuente autorizada',
  subir_presupuesto_fuentes: 'subir el presupuesto de lectura de fuentes',
  gestionar_administradores: 'agregar o quitar un administrador',
  borrar_cliente: 'borrar un negocio cliente y todos sus datos',
};

export interface CodeRequestResult {
  expira_en_segundos: number;
  /** Dónde leer el código (lo dice el programa). */
  donde?: string;
}

export async function requestConfirmationCode(accion: CriticalAction): Promise<CodeRequestResult> {
  const res = await api.post<Partial<CodeRequestResult> | undefined>(REQUEST_PATH, { accion });
  const secs = res?.expira_en_segundos;
  return { expira_en_segundos: typeof secs === 'number' && secs > 0 ? secs : 300, donde: typeof res?.donde === 'string' ? res.donde : undefined };
}

/** `true` cuando el programa todavía no ofrece códigos de confirmación (la ruta no existe). */
export function isCodeServiceMissing(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 404 || err.status === 405);
}

/** `true` cuando el programa rechazó la acción por un código incorrecto o vencido. */
export function isWrongCode(err: unknown): boolean {
  return (
    err instanceof ApiError &&
    (err.status === 428 || err.code === 'codigo_incorrecto' || err.code === 'confirmacion_requerida')
  );
}

/** `true` cuando la acción exige un código que aún no se pidió. */
export function needsCode(err: unknown): boolean {
  return (
    err instanceof ApiError &&
    (err.status === 428 || err.code === 'requiere_codigo_confirmacion' || err.code === 'confirmacion_requerida')
  );
}
