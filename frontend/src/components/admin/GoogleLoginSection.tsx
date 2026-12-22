import { useState } from 'react';
import type { FormEvent } from 'react';
import { CircleCheck, Copy, KeyRound, Unplug } from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { api, userMessage } from '../../api/client';
import { useResource } from '../../api/hooks';
import type { GoogleStatus } from '../../api/panel';
import { Button } from '../ui/Button';
import { useCodeGate } from '../ui/CodeGate';
import { FormField, TextInput } from '../ui/FormField';
import { ResourceView } from '../ui/PageParts';
import { useToast } from '../ui/Toast';

/** Rutas de la PLATAFORMA (`/api/admin/`): aunque el administrador esté viendo un negocio, las atiende la plataforma. */
const STATUS_PATH = '/api/admin/google/status';
const SAVE_PATH = '/api/admin/google/credentials';
const STATUS_KEY = 'admin-google-status';

/** URI de redirección que hay que registrar en Google Cloud (mismo origen que el panel). */
function redirectUris(origin: string) {
  return [
    { label: 'Inicio de sesión (obligatoria)', uri: `${origin}/api/auth/google/callback` },
    { label: 'Conexión de Drive y Calendar de los negocios', uri: `${origin}/api/oauth/google/callback` },
  ];
}

function CopyRow({ label, uri }: { label: string; uri: string }) {
  const toast = useToast();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(uri);
      toast.push({ tone: 'exito', title: 'Copiada', message: 'Péguela en Google Cloud > Credenciales > URI de redireccionamiento autorizados.' });
    } catch {
      toast.push({ tone: 'error', title: 'No se pudo copiar', message: 'Selecciónela y cópiela a mano.' });
    }
  };
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2">
      <div className="min-w-0">
        <p className="text-small font-semibold text-ink-2">{label}</p>
        <code className="block break-all font-mono text-small text-ink">{uri}</code>
      </div>
      <Button variant="tertiary" onClick={() => void copy()} icon={<Copy size={16} aria-hidden="true" />} aria-label={`Copiar ${uri}`}>
        Copiar
      </Button>
    </li>
  );
}

/**
 * Administración (`/admin`, solo administrador de REDXORIA): el ID y el secreto del cliente OAuth de Google
 * son de toda la plataforma (el inicio de sesión de todos y la conexión de Drive de cada negocio).
 * El secreto nunca se muestra ni se guarda en la caché del navegador.
 */
export function GoogleLoginSection() {
  const toast = useToast();
  const qc = useQueryClient();
  const gate = useCodeGate();
  const q = useResource<GoogleStatus>(STATUS_KEY, STATUS_PATH);
  const [clientId, setClientId] = useState('');
  const [clientSecret, setClientSecret] = useState('');
  const [fieldErr, setFieldErr] = useState<{ id?: string; secret?: string }>({});
  const [saving, setSaving] = useState(false);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const err: { id?: string; secret?: string } = {};
    if (clientId.trim().length < 10) err.id = 'Escriba el ID de cliente completo que le dio Google (mínimo 10 caracteres).';
    if (clientSecret.trim().length < 10) err.secret = 'Escriba el secreto de cliente completo (mínimo 10 caracteres).';
    setFieldErr(err);
    if (err.id || err.secret) return;
    const body = { client_id: clientId.trim(), client_secret: clientSecret.trim() };
    setSaving(true);
    // Sin useMutation: el secreto no pasa por la caché de TanStack Query.
    void gate
      .attempt('guardar_credenciales', (codigo) => api.post(SAVE_PATH, { ...body, ...(codigo ? { codigo } : {}) }), {
        confirmLabel: 'Guardar credenciales',
        onSuccess: () => {
          setClientSecret('');
          setClientId('');
          ['google-status', STATUS_KEY].forEach((k) => void qc.invalidateQueries({ queryKey: [k] }));
          toast.push({ tone: 'exito', title: 'Credenciales guardadas', message: 'Ya se puede entrar con «Continuar con Google».' });
        },
        onError: (err) => {
          setClientSecret('');
          toast.push({ tone: 'error', title: 'No se pudieron guardar las credenciales', message: userMessage(err) });
        },
      })
      .finally(() => setSaving(false));
  };

  return (
    <section aria-labelledby="google-login-titulo">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-line bg-surface text-brand">
          <KeyRound size={18} aria-hidden="true" />
        </span>
        <div>
          <h2 id="google-login-titulo" className="text-h2 font-semibold text-ink">
            Inicio de sesión con Google
          </h2>
          <p className="mt-1 max-w-prose text-base text-ink-2">
            El ID y el secreto del cliente OAuth de Google son de toda la plataforma: con ellos entran todas las personas y cada
            negocio conecta su Drive y su Calendar. Solo el administrador de REDXORIA los cambia; guardarlos pide el código de
            confirmación.
          </p>
        </div>
      </div>
      <div className="mt-4 space-y-5 rounded-lg border border-line bg-surface p-4 shadow-card">
        <ResourceView
          query={q}
          endpoint={STATUS_PATH}
          fallback="cards"
          notConnected={{ title: 'Inicio de sesión con Google no disponible', description: 'Esta versión del programa no permite configurarlo desde el panel.' }}
          empty={{ title: 'Sin estado de Google', description: 'El programa todavía no informó el estado.' }}
        >
          {(s) => (
            <div className="space-y-5">
              <p
                className={
                  s.configurada
                    ? 'inline-flex min-h-8 items-center gap-1.5 rounded-full bg-sem-exito-bg px-3 text-chip font-semibold text-sem-exito-fg'
                    : 'inline-flex min-h-8 items-center gap-1.5 rounded-full bg-surface-3 px-3 text-chip font-semibold text-ink-2'
                }
              >
                {s.configurada ? <CircleCheck size={16} aria-hidden="true" /> : <Unplug size={16} aria-hidden="true" />}
                {s.configurada ? 'Configurado: se puede entrar con Google' : 'Sin configurar: falta guardar el ID y el secreto'}
              </p>

              <div>
                <h3 className="eyebrow">URI de redirección para Google Cloud</h3>
                <p className="mt-1 text-small text-ink-2">
                  Regístrelas en el cliente OAuth de tipo «Aplicación web» (Google Cloud &gt; APIs y servicios &gt; Credenciales).
                </p>
                <ul className="mt-1 divide-y divide-line">
                  {redirectUris(window.location.origin).map((r) => (
                    <CopyRow key={r.uri} label={r.label} uri={r.uri} />
                  ))}
                </ul>
              </div>

              <form onSubmit={submit} noValidate className="space-y-3 border-t border-line pt-4" aria-label="Credenciales de Google de la plataforma">
                <h3 className="text-h3 font-semibold text-ink">
                  {s.configurada ? 'Reemplazar el ID y el secreto de Google' : 'Guardar el ID y el secreto de Google'}
                </h3>
                <p className="text-small text-ink-2">Se guardan cifrados en el servidor y no se vuelven a mostrar.</p>
                <div className="grid gap-3 md:grid-cols-2">
                  <FormField label="ID de cliente" error={fieldErr.id}>
                    {(p) => <TextInput {...p} value={clientId} onChange={(e) => setClientId(e.target.value)} autoComplete="off" spellCheck={false} />}
                  </FormField>
                  <FormField label="Secreto de cliente" error={fieldErr.secret}>
                    {(p) => (
                      <TextInput {...p} type="password" value={clientSecret} onChange={(e) => setClientSecret(e.target.value)} autoComplete="off" spellCheck={false} />
                    )}
                  </FormField>
                </div>
                <Button type="submit" variant="secondary" loading={saving} loadingLabel="Guardando...">
                  Guardar credenciales
                </Button>
              </form>
            </div>
          )}
        </ResourceView>
      </div>
      {gate.dialog}
    </section>
  );
}
