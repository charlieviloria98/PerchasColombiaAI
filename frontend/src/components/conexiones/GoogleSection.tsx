import { useState } from 'react';
import type { FormEvent } from 'react';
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
import { FormField, TextInput } from '../ui/FormField';
import { Card, ResourceView } from '../ui/PageParts';
import { useToast } from '../ui/Toast';

const STATE_TEXT: Record<GoogleState, { label: string; tone: 'ok' | 'warn' | 'off' }> = {
  sin_configurar: { label: 'Sin configurar: falta guardar el ID y el secreto de Google', tone: 'off' },
  sin_conectar: { label: 'Configurada, pero sin conectar', tone: 'off' },
  conectada: { label: 'Conectada', tone: 'ok' },
  parcial: { label: 'Conectada con permisos incompletos', tone: 'warn' },
  requiere_reconexion: { label: 'Hay que volver a conectar', tone: 'warn' },
};

const FEATURE_LABELS: Record<string, string> = {
  drive_lectura: 'Leer fotos, videos y el documento maestro',
  drive_archivos: 'Crear carpetas propias de Perchas',
  calendario: 'Calendario «Perchas – Publicaciones»',
};

export function GoogleSection() {
  const toast = useToast();
  const q = useResource<GoogleStatus>('google-status', '/api/oauth/google/status');
  const [clientId, setClientId] = useState('');
  const [clientSecret, setClientSecret] = useState('');
  const [fieldErr, setFieldErr] = useState<{ id?: string; secret?: string }>({});
  const [withCalendar, setWithCalendar] = useState(false);
  const [confirmOut, setConfirmOut] = useState(false);
  const [wipe, setWipe] = useState(false);

  const [savingCreds, setSavingCreds] = useState(false);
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

  const submitCreds = (e: FormEvent) => {
    e.preventDefault();
    const err: { id?: string; secret?: string } = {};
    if (clientId.trim().length < 10) err.id = 'Escriba el ID de cliente completo que le dio Google (mínimo 10 caracteres).';
    if (clientSecret.trim().length < 10) err.secret = 'Escriba el secreto de cliente completo (mínimo 10 caracteres).';
    setFieldErr(err);
    if (err.id || err.secret) return;
    const body = { client_id: clientId.trim(), client_secret: clientSecret.trim() };
    setSavingCreds(true);
    // Sin useMutation: el secreto no pasa por la caché de TanStack Query.
    void gate
      .attempt('guardar_credenciales', (codigo) => api.post('/api/oauth/google/credentials', { ...body, ...(codigo ? { codigo } : {}) }), {
        confirmLabel: 'Guardar credenciales',
        onSuccess: () => {
          setClientSecret('');
          setClientId('');
          void qc.invalidateQueries({ queryKey: ['google-status'] });
          toast.push({ tone: 'exito', title: 'Credenciales guardadas', message: 'Quedaron guardadas en este computador. Ahora pulse «Conectar con Google».' });
        },
        onError: (err) => {
          setClientSecret('');
          toast.push({ tone: 'error', title: 'No se pudieron guardar las credenciales', message: userMessage(err) });
        },
      })
      .finally(() => setSavingCreds(false));
  };

  return (
    <Card title="Google Drive y Calendar">
      <div className="mb-4 rounded-md border border-[color-mix(in_srgb,var(--color-primary)_14%,transparent)] bg-primary-soft px-4 py-3 text-small text-ink">
        <p className="font-semibold">{AVISO_GOOGLE.title}</p>
        <p className="mt-1">{AVISO_GOOGLE.text}</p>
        <p className="mt-1">
          <Link to={RUTA_PRIVACIDAD} className="font-semibold text-primary underline">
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

              <form onSubmit={submitCreds} noValidate className="space-y-3 border-t border-line pt-4" aria-label="Credenciales de Google">
                <h3 className="text-h3 font-semibold text-ink">
                  {s.configurada ? 'Reemplazar el ID y el secreto de Google' : 'Guardar el ID y el secreto de Google'}
                </h3>
                <p className="text-small text-ink-2">Se guardan cifrados en este computador y no se vuelven a mostrar.</p>
                <div className="grid gap-3 md:grid-cols-2">
                  <FormField label="ID de cliente" error={fieldErr.id}>
                    {(p) => <TextInput {...p} value={clientId} onChange={(e) => setClientId(e.target.value)} autoComplete="off" spellCheck={false} />}
                  </FormField>
                  <FormField label="Secreto de cliente" error={fieldErr.secret}>
                    {(p) => (
                      <TextInput {...p} type="password" value={clientSecret} onChange={(e) => setClientSecret(e.target.value)} autoComplete="new-password" spellCheck={false} />
                    )}
                  </FormField>
                </div>
                <Button type="submit" variant="secondary" loading={savingCreds} loadingLabel="Guardando...">
                  Guardar credenciales
                </Button>
              </form>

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
                {!s.configurada ? <p className="text-small text-ink-2">Primero guarde el ID y el secreto para poder conectar.</p> : null}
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
        keeps={
          <>
            <span className="block">Lo ya publicado y el historial no se borran.</span>
            <label className="mt-2 flex items-start gap-2 text-small">
              <input type="checkbox" className="mt-1 h-4 w-4 accent-[var(--color-primary)]" checked={wipe} onChange={(e) => setWipe(e.target.checked)} />
              <span>También borrar el ID y el secreto guardados</span>
            </label>
          </>
        }
        confirmLabel="Desconectar"
        busy={disconnecting}
        onConfirm={() => void doDisconnect(wipe)}
        onCancel={() => setConfirmOut(false)}
      />
      {gate.dialog}
    </Card>
  );
}
