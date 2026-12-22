import { useState } from 'react';
import { CircleCheck, TriangleAlert, Unplug } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, userMessage } from '../../api/client';
import { useResource } from '../../api/hooks';
import { useAction } from '../../api/panel';
import type { GoogleDisconnect, GoogleStart, GoogleState, GoogleStatus } from '../../api/panel';
import { AVISO_GOOGLE, RUTA_PRIVACIDAD } from '../../legal/avisos';
import { formatDateTime } from '../../lib/format';
import { Button } from '../ui/Button';
import { useCodeGate } from '../ui/CodeGate';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { Card, ResourceView } from '../ui/PageParts';
import { useToast } from '../ui/Toast';

const STATE_TEXT: Record<GoogleState, { label: string; tone: 'ok' | 'warn' | 'off' }> = {
  sin_configurar: { label: 'Sin configurar', tone: 'off' },
  sin_conectar: { label: 'Configurada, pero sin conectar', tone: 'off' },
  conectada: { label: 'Conectada', tone: 'ok' },
  parcial: { label: 'Conectada con permisos incompletos', tone: 'warn' },
  requiere_reconexion: { label: 'Hay que volver a conectar', tone: 'warn' },
};

/** El ID y el secreto de Google son de toda la plataforma: se guardan en Administración (`/admin`, solo administrador). */
const NOT_CONFIGURED_TEXT = 'El administrador de REDXORIA aún no configuró el inicio de sesión con Google.';

const FEATURE_LABELS: Record<string, string> = {
  drive_lectura: 'Leer fotos, videos y el documento maestro',
  drive_archivos: 'Crear carpetas propias de Perchas',
  calendario: 'Calendario «Perchas – Publicaciones»',
};

export function GoogleSection() {
  const toast = useToast();
  const q = useResource<GoogleStatus>('google-status', '/api/oauth/google/status');
  const [withCalendar, setWithCalendar] = useState(false);
  const [confirmOut, setConfirmOut] = useState(false);

  const start = useAction<boolean, GoogleStart>({
    run: (calendar) => api.get<GoogleStart>('/api/oauth/google/start', { calendar }),
    errorTitle: 'No se pudo iniciar la conexión',
    onDone: (r) => {
      // Se abre en otra pestaña (sin acceso a esta); al terminar, la persona pulsa "Actualizar estado".
      window.open(r.url, '_blank', 'noopener,noreferrer');
      toast.push({
        tone: 'info',
        title: 'Continúe en la pestaña de Google',
        message: `Autorice el acceso y vuelva aquí. El enlace vence en ${Math.round(r.expira_en_segundos / 60)} minutos.`,
      });
    },
  });
  const gate = useCodeGate();
  const qc = useQueryClient();
  const [disconnecting, setDisconnecting] = useState(false);
  // Desconectar es una acción crítica (F7-04): se intenta sin código y, si el programa lo pide, se abre el diálogo.
  const doDisconnect = async (borrar: boolean) => {
    setDisconnecting(true);
    let out: GoogleDisconnect | undefined;
    await gate.attempt(
      'desconectar_cuenta',
      async (codigo) => {
        out = await api.post<GoogleDisconnect>('/api/oauth/google/disconnect', { borrar_credenciales: borrar, ...(codigo ? { codigo } : {}) });
      },
      {
        confirmLabel: 'Desconectar Google',
        onSuccess: () => {
          ['google-status', 'system-status', 'drive-root'].forEach((k) => void qc.invalidateQueries({ queryKey: [k] }));
          toast.push({
            tone: 'exito',
            title: 'Google desconectado',
            message: out?.aviso ?? (out?.revocada_en_google ? 'El permiso también se retiró en Google.' : 'Retire también el permiso en su cuenta de Google.'),
          });
        },
        onError: (err) => toast.push({ tone: 'error', title: 'No se pudo desconectar', message: userMessage(err) }),
      },
    );
    setDisconnecting(false);
    setConfirmOut(false);
  };

  return (
    <Card title="Google Drive y Calendar">
      <div className="mb-4 rounded-md border border-line bg-surface-2 px-4 py-3 text-small text-ink">
        <p className="font-semibold">{AVISO_GOOGLE.title}</p>
        <p className="mt-1">{AVISO_GOOGLE.text}</p>
        <p className="mt-1">
          <Link to={RUTA_PRIVACIDAD} className="font-semibold text-brand-fg underline">
            Ver política de privacidad
          </Link>
        </p>
      </div>

      <ResourceView
        query={q}
        endpoint="/api/oauth/google/status"
        fallback="cards"
        notConnected={{ title: 'La conexión con Google aún no está disponible', description: 'Falta conectar este servicio con el programa.' }}
        empty={{ title: 'Sin estado de Google', description: 'El programa todavía no informó el estado.' }}
      >
        {(s) => {
          const t = STATE_TEXT[s.estado];
          const Icon = t.tone === 'ok' ? CircleCheck : t.tone === 'warn' ? TriangleAlert : Unplug;
          const cls =
            t.tone === 'ok' ? 'bg-sem-exito-bg text-sem-exito-fg' : t.tone === 'warn' ? 'bg-sem-aviso-bg text-sem-aviso-fg' : 'bg-surface-3 text-ink-2';
          return (
            <div className="space-y-5">
              <div className="flex flex-wrap items-center gap-3">
                <p className={`inline-flex min-h-8 items-center gap-1.5 rounded-full px-3 text-chip font-semibold ${cls}`}>
                  <Icon size={16} aria-hidden="true" />
                  {t.label}
                </p>
                {s.conectada_en ? <p className="text-small text-ink-2">Desde {formatDateTime(s.conectada_en)}</p> : null}
                <Button variant="tertiary" onClick={() => void q.refetch()} loading={q.isFetching} loadingLabel="Actualizando...">
                  Actualizar estado
                </Button>
              </div>
              {s.mensaje ? <p className="text-base text-ink-2">{s.mensaje}</p> : null}

              <ul aria-label="Permisos concedidos" className="grid gap-1 text-small text-ink-2 sm:grid-cols-2">
                {(Object.keys(s.permisos) as (keyof GoogleStatus['permisos'])[]).map((k) => (
                  <li key={k} className="flex items-center gap-2">
                    {s.permisos[k] ? (
                      <CircleCheck size={16} aria-hidden="true" className="text-sem-exito-fg" />
                    ) : (
                      <Unplug size={16} aria-hidden="true" className="text-ink-muted" />
                    )}
                    <span>
                      {FEATURE_LABELS[k] ?? k}: <strong>{s.permisos[k] ? 'permitido' : 'sin permiso'}</strong>
                    </span>
                  </li>
                ))}
              </ul>
              {s.funciones_no_disponibles.length > 0 ? (
                <p className="rounded-md bg-sem-aviso-bg p-3 text-small font-semibold text-sem-aviso-fg">
                  Funciones no disponibles por ahora: {s.funciones_no_disponibles.join(', ')}.
                </p>
              ) : null}

              <div className="space-y-3 border-t border-line pt-4">
                <label className="flex min-h-touch items-center gap-3 text-base text-ink">
                  <input
                    type="checkbox"
                    className="h-5 w-5 accent-[var(--color-primary)]"
                    checked={withCalendar}
                    onChange={(e) => setWithCalendar(e.target.checked)}
                  />
                  También conectar Google Calendar (solo el calendario «Perchas – Publicaciones»)
                </label>
                <div className="flex flex-wrap gap-2">
                  <Button
                    onClick={() => start.mutate(withCalendar)}
                    disabled={!s.configurada}
                    loading={start.isPending}
                    loadingLabel="Abriendo Google..."
                  >
                    {s.conectada ? 'Volver a conectar con Google' : 'Conectar con Google'}
                  </Button>
                  {s.conectada || s.estado === 'requiere_reconexion' || s.estado === 'parcial' ? (
                    <Button variant="danger" onClick={() => setConfirmOut(true)}>
                      Desconectar Google
                    </Button>
                  ) : null}
                </div>
                {!s.configurada ? <p className="text-small text-ink-2">{NOT_CONFIGURED_TEXT}</p> : null}
              </div>
            </div>
          );
        }}
      </ResourceView>

      <ConfirmDialog
        open={confirmOut}
        tone="danger"
        title="¿Desconectar Google?"
        description="Perchas dejará de leer sus fotos, videos y el documento maestro, y no podrá sincronizar el calendario."
        keeps="Lo ya publicado y el historial no se borran."
        confirmLabel="Desconectar"
        busy={disconnecting}
        onConfirm={() => void doDisconnect(false)}
        onCancel={() => setConfirmOut(false)}
      />
      {gate.dialog}
    </Card>
  );
}
