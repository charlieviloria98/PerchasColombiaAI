import { useState } from 'react';
import type { FormEvent } from 'react';

import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, userMessage } from '../../api/client';
import { useResource } from '../../api/hooks';
import { useAction } from '../../api/panel';
import type { ComposioAccounts, ComposioNetwork, ComposioStatus } from '../../api/panel';
import { AVISO_COMPOSIO, RUTA_PRIVACIDAD } from '../../legal/avisos';
import { Button } from '../ui/Button';
import { useCodeGate } from '../ui/CodeGate';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { FormField, SelectInput, TextInput } from '../ui/FormField';
import { Card, ResourceView } from '../ui/PageParts';
import { useToast } from '../ui/Toast';

const NET_LABEL: Record<ComposioNetwork, string> = { FACEBOOK: 'Facebook (página)', INSTAGRAM: 'Instagram (cuenta profesional)' };
const TARGET_LABEL: Record<ComposioNetwork, string> = { FACEBOOK: 'Página de Facebook', INSTAGRAM: 'Cuenta de Instagram (ig_user_id)' };

const STATE_TEXT: Record<string, string> = {
  ACTIVE: 'Funcionando',
  SIN_ELEGIR: 'Sin elegir',
  SIN_VERIFICAR: 'No se pudo verificar ahora',
  NO_ENCONTRADA: 'La cuenta ya no existe en Composio',
};
const stateText = (s: string) => STATE_TEXT[s] ?? `Estado en Composio: ${s}`;

interface Choice {
  account: string;
  target: string;
}

function AccountChooser({ status }: { status: ComposioStatus }) {
  const accounts = useResource<ComposioAccounts>('composio-accounts', '/api/composio/accounts');
  const [choice, setChoice] = useState<Partial<Record<ComposioNetwork, Choice>>>({});
  const save = useAction<Partial<Record<ComposioNetwork, Choice>>>({
    run: (c) => {
      const body: Record<string, { connected_account_id: string; target_id: string; etiqueta: string }> = {};
      for (const net of ['FACEBOOK', 'INSTAGRAM'] as const) {
        const ch = c[net];
        if (!ch) continue;
        const acc = accounts.data?.cuentas.find((a) => a.id === ch.account);
        body[net.toLowerCase()] = { connected_account_id: ch.account, target_id: ch.target, etiqueta: acc?.etiqueta ?? '' };
      }
      return api.put('/api/composio/accounts', body);
    },
    invalidate: ['composio-status', 'system-status'],
    okTitle: 'Cuentas elegidas',
    okMessage: 'Perchas publicará en la página y la cuenta que eligió.',
    errorTitle: 'No se pudo guardar la elección',
    onDone: () => setChoice({}),
  });

  return (
    <div className="space-y-4 border-t border-line pt-4">
      <h3 className="text-h3 font-semibold text-ink">Elegir dónde se publica</h3>
      <ResourceView
        query={accounts}
        endpoint="/api/composio/accounts"
        fallback="cards"
        notConnected={{ title: 'La elección de cuentas aún no está disponible', description: 'Falta conectar este servicio con el programa.' }}
        empty={{ title: 'No hay cuentas conectadas en Composio', description: 'Conecte su Instagram y su página de Facebook en Composio y vuelva aquí.' }}
        isEmpty={(d) => d.cuentas.length === 0}
      >
        {(d) => (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate(choice);
            }}
          >
            {(['FACEBOOK', 'INSTAGRAM'] as const).map((net) => {
              const options = d.cuentas.filter((a) => a.red === net);
              const current = status.redes.find((r) => r.red === net);
              const ch = choice[net];
              const acc = options.find((a) => a.id === (ch?.account ?? current?.cuenta_id));
              const targetValue = ch?.target ?? (acc && acc.id === current?.cuenta_id ? (current?.destino_id ?? '') : '');
              return (
                <fieldset key={net} className="space-y-3 rounded-lg border border-line p-3">
                  <legend className="px-1 text-base font-semibold text-ink">{NET_LABEL[net]}</legend>
                  {options.length === 0 ? (
                    <p className="text-small text-ink-2">No hay cuentas de esta red en Composio.</p>
                  ) : (
                    <div className="grid gap-3 md:grid-cols-2">
                      <FormField label={`Cuenta de ${net === 'FACEBOOK' ? 'Facebook' : 'Instagram'} en Composio`}>
                        {(p) => (
                          <SelectInput
                            {...p}
                            value={acc?.id ?? ''}
                            onChange={(e) => setChoice((c) => ({ ...c, [net]: { account: e.target.value, target: '' } }))}
                          >
                            <option value="">Elija una cuenta</option>
                            {options.map((a) => (
                              <option key={a.id} value={a.id} disabled={!a.activa}>
                                {a.etiqueta || a.id} {a.activa ? '' : `(${a.estado})`}
                              </option>
                            ))}
                          </SelectInput>
                        )}
                      </FormField>
                      <FormField label={TARGET_LABEL[net]} hint={acc && acc.destinos.length === 0 ? 'Composio no devolvió destinos para esta cuenta.' : undefined}>
                        {(p) => (
                          <SelectInput
                            {...p}
                            value={targetValue}
                            disabled={!acc}
                            onChange={(e) => acc && setChoice((c) => ({ ...c, [net]: { account: acc.id, target: e.target.value } }))}
                          >
                            <option value="">Elija una opción</option>
                            {(acc?.destinos ?? []).map((t) => (
                              <option key={t.id} value={t.id}>
                                {t.nombre} ({t.id})
                              </option>
                            ))}
                          </SelectInput>
                        )}
                      </FormField>
                    </div>
                  )}
                </fieldset>
              );
            })}
            <Button
              type="submit"
              disabled={Object.values(choice).length === 0 || Object.values(choice).some((c) => !c?.target)}
              loading={save.isPending}
              loadingLabel="Guardando..."
            >
              Guardar elección
            </Button>
          </form>
        )}
      </ResourceView>
    </div>
  );
}

export function ComposioSection() {
  const toast = useToast();
  const q = useResource<ComposioStatus>('composio-status', '/api/composio/status');
  const [key, setKey] = useState('');
  const [accepted, setAccepted] = useState(false);
  const [keyErr, setKeyErr] = useState<string>();
  const [confirmOut, setConfirmOut] = useState(false);

  const saveKey = useAction<string>({
    run: (api_key) => api.post('/api/composio/credentials', { api_key }),
    invalidate: ['composio-status', 'composio-accounts', 'system-status'],
    okTitle: 'Clave guardada',
    okMessage: 'Quedó en el Administrador de credenciales de este computador. No se vuelve a mostrar.',
    errorTitle: 'No se pudo guardar la clave',
    onDone: () => setKey(''),
  });
  const gate = useCodeGate();
  const qc = useQueryClient();
  const [disconnecting, setDisconnecting] = useState(false);
  // Desconectar es una acción crítica (F7-04): se intenta sin código y, si el programa lo pide, se abre el diálogo.
  const doDisconnect = async () => {
    setDisconnecting(true);
    let nota = '';
    await gate.attempt(
      'desconectar_cuenta',
      async (codigo) => {
        const r = await api.post<{ desconectada: boolean; nota: string }>('/api/composio/disconnect', codigo ? { codigo } : {});
        nota = r.nota;
      },
      {
        confirmLabel: 'Desconectar Composio',
        onSuccess: () => {
          ['composio-status', 'composio-accounts', 'system-status'].forEach((k) => void qc.invalidateQueries({ queryKey: [k] }));
          toast.push({ tone: 'aviso', title: 'Composio desconectado en este computador', message: nota });
        },
        onError: (err) => toast.push({ tone: 'error', title: 'No se pudo desconectar', message: userMessage(err) }),
      },
    );
    setDisconnecting(false);
    setConfirmOut(false);
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const k = key.trim();
    if (!accepted) return setKeyErr('Marque la casilla para confirmar que entiende cómo Composio guarda los datos.');
    if (k.length < 8 || /\s/.test(k)) return setKeyErr('La clave debe tener al menos 8 caracteres y no puede llevar espacios.');
    setKeyErr(undefined);
    saveKey.mutate(k);
  };

  return (
    <Card title="Composio (Instagram y Facebook)">
      <div className="mb-4 rounded-md border-l-4 border-primary bg-primary-soft p-3 text-small text-ink">
        <p className="font-semibold">{AVISO_COMPOSIO.title}</p>
        <p className="mt-1">{AVISO_COMPOSIO.intro}</p>
        <ul className="mt-1 list-disc space-y-0.5 pl-5">
          {AVISO_COMPOSIO.points.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
        <p className="mt-1">
          <Link to={RUTA_PRIVACIDAD} className="font-semibold text-primary underline">
            Ver política de privacidad
          </Link>
        </p>
      </div>

      <ResourceView
        query={q}
        endpoint="/api/composio/status"
        fallback="cards"
        notConnected={{ title: 'Composio aún no está conectado al programa', description: 'Falta conectar este servicio con el programa.', motif: 'aguja' }}
        empty={{ title: 'Sin estado de Composio', description: 'El programa todavía no informó el estado.' }}
      >
        {(s) => (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-3">
              <p
                className={`inline-flex min-h-8 items-center rounded-full px-3 text-chip font-semibold ${
                  s.configurada ? 'bg-sem-exito-bg text-sem-exito-fg' : 'bg-surface-3 text-ink-2'
                }`}
              >
                {s.configurada ? 'Clave guardada' : 'Sin clave de API'}
              </p>
              {s.configurada ? (
                <p className="text-small text-ink-2">
                  {s.alcanzable === false ? 'No se pudo hablar con Composio ahora.' : 'Composio responde.'} Herramientas v{s.version_herramientas}
                </p>
              ) : null}
              <Button variant="tertiary" onClick={() => void q.refetch()} loading={q.isFetching} loadingLabel="Actualizando...">
                Actualizar estado
              </Button>
            </div>

            <ul aria-label="Estado por red" className="grid gap-3 md:grid-cols-2">
              {s.redes.map((r) => (
                <li key={r.red} className="rounded-lg border border-line p-3">
                  <p className="text-base font-semibold text-ink">{NET_LABEL[r.red]}</p>
                  <p className={`text-small font-semibold ${r.estado === 'ACTIVE' ? 'text-sem-exito-fg' : 'text-ink-2'}`}>{stateText(r.estado)}</p>
                  {r.destino_id ? <p className="font-mono text-[0.875rem] text-ink-2">Destino: {r.destino_id}</p> : null}
                  {r.pausada_por_cuenta ? (
                    <p className="mt-1 text-small font-semibold text-sem-aviso-fg">Publicación pausada: {r.pausada_por_cuenta}</p>
                  ) : null}
                </li>
              ))}
            </ul>

            <form onSubmit={submit} noValidate className="space-y-3 border-t border-line pt-4" aria-label="Formulario de la clave de Composio">
              <h3 className="text-h3 font-semibold text-ink">{s.configurada ? 'Reemplazar la clave de API' : 'Pegar la clave de API'}</h3>
              <FormField
                label="Clave de API de Composio"
                hint="Se guarda en este computador y no se vuelve a mostrar. Si la pierde, genere otra en Composio."
                error={keyErr}
              >
                {(p) => (
                  <TextInput {...p} type="password" value={key} onChange={(e) => setKey(e.target.value)} autoComplete="new-password" spellCheck={false} />
                )}
              </FormField>
              <label className="flex items-start gap-3 text-base text-ink">
                <input
                  type="checkbox"
                  className="mt-1 h-5 w-5 shrink-0 accent-[var(--color-primary)]"
                  checked={accepted}
                  onChange={(e) => setAccepted(e.target.checked)}
                />
                <span>{AVISO_COMPOSIO.checkbox}</span>
              </label>
              <Button type="submit" loading={saveKey.isPending} loadingLabel="Guardando...">
                Guardar clave
              </Button>
            </form>

            {s.configurada ? <AccountChooser status={s} /> : null}

            {s.configurada ? (
              <div className="border-t border-line pt-4">
                <Button variant="danger" onClick={() => setConfirmOut(true)}>
                  Desconectar Composio
                </Button>
              </div>
            ) : null}
          </div>
        )}
      </ResourceView>

      <ConfirmDialog
        open={confirmOut}
        tone="danger"
        title="¿Desconectar Composio?"
        description="Perchas borrará la clave y la elección de cuentas en este computador y dejará de publicar en Instagram y Facebook."
        keeps="Para revocar el acceso del todo, elimine también la clave en Composio y desconecte las cuentas allí, en Instagram y en Facebook. Lo ya publicado no se borra."
        confirmLabel="Desconectar"
        busy={disconnecting}
        onConfirm={() => void doDisconnect()}
        onCancel={() => setConfirmOut(false)}
      />
      {gate.dialog}
    </Card>
  );
}
