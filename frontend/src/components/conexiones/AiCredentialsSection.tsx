import { useState } from 'react';
import type { FormEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { aiCredentials, AI_CREDENTIALS_PATH } from '../../api/ai';
import type { AiCredentialsStatus } from '../../api/ai';
import { userMessage } from '../../api/client';
import { useResource } from '../../api/hooks';
import { Button } from '../ui/Button';
import { useCodeGate } from '../ui/CodeGate';
import { FormField, TextInput } from '../ui/FormField';
import { Card, ResourceView } from '../ui/PageParts';
import { useToast } from '../ui/Toast';
import { AVISO_IA } from '../../legal/avisos';

/**
 * Conexiones > Inteligencia artificial: clave de la API de Claude.
 * La clave vive solo en el estado mientras se escribe: se limpia al guardar y nunca se vuelve a mostrar.
 */
export function AiCredentialsSection() {
  const q = useResource<AiCredentialsStatus>('ai-credentials', AI_CREDENTIALS_PATH);
  const qc = useQueryClient();
  const toast = useToast();
  const gate = useCodeGate();
  const [key, setKey] = useState('');
  const [err, setErr] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [restart, setRestart] = useState(false);

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['ai-credentials'] });
    void qc.invalidateQueries({ queryKey: ['system-status'] });
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    const value = key.trim();
    if (value.length < 20) return setErr('Pegue la clave completa de la API de Claude (empieza por «sk-ant-»).');
    setErr(undefined);
    setBusy(true);
    // Sin useMutation: la clave no pasa por la caché de TanStack Query. Solo vive en este cierre hasta enviarse.
    await gate.attempt('guardar_credenciales', async (codigo) => {
      const res = await aiCredentials.save(value, codigo);
      setRestart(res?.requiere_reinicio === true);
    }, {
      confirmLabel: 'Guardar clave',
      description: 'Para guardar la clave de Claude el programa pide un código de confirmación.',
      onSuccess: () => {
        setKey('');
        toast.push({ tone: 'exito', title: 'Clave guardada', message: 'Quedó en el Administrador de credenciales de Windows.' });
        refresh();
      },
      onError: (error) => {
        setKey('');
        setErr(userMessage(error));
      },
    });
    setBusy(false);
  };

  const remove = () =>
    void gate.attempt('guardar_credenciales', (codigo) => aiCredentials.remove(codigo), {
      confirmLabel: 'Quitar clave',
      description: 'Se borra la clave de Claude de este computador. La IA dejará de generar textos hasta que guarde otra.',
      onSuccess: () => {
        setRestart(false);
        toast.push({ tone: 'exito', title: 'Clave quitada', message: 'La clave de Claude ya no está en este computador.' });
        refresh();
      },
      onError: (error) => toast.push({ tone: 'error', title: 'No se pudo quitar la clave', message: userMessage(error) }),
    });

  return (
    <Card title="Inteligencia artificial (Claude)">
      <div className="space-y-4">
        <ResourceView
          query={q}
          endpoint={AI_CREDENTIALS_PATH}
          fallback="cards"
          notConnected={{ title: 'La clave de la IA aún no está conectada', description: 'Falta conectar este ajuste con el programa.' }}
          empty={{ title: 'Sin datos', description: 'No se pudo saber si la clave está configurada.' }}
        >
          {(d) => (
            <p className="text-base text-ink" data-testid="ai-key-status">
              Estado de la clave: <strong>{d.configurada ? 'Configurada' : 'No configurada'}</strong>
            </p>
          )}
        </ResourceView>

        {restart ? (
          <p role="status" className="rounded-md bg-sem-aviso-bg p-3 text-small font-semibold text-sem-aviso-fg">
            Cierre y vuelva a abrir Perchas para que la nueva clave se use.
          </p>
        ) : null}

        <form noValidate onSubmit={(e) => void save(e)} className="max-w-xl space-y-3" aria-label="Clave de la API de Claude">
          <FormField label="Clave de la API de Claude" hint="Se guarda en el Administrador de credenciales de Windows. Nunca se vuelve a mostrar." error={err}>
            {(p) => (
              <TextInput {...p} type="password" autoComplete="new-password" spellCheck={false} value={key} onChange={(e) => setKey(e.target.value)} />
            )}
          </FormField>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" loading={busy} loadingLabel="Guardando...">
              Guardar clave
            </Button>
            <Button variant="danger" onClick={remove} disabled={busy || q.data?.configurada !== true}>
              Quitar clave
            </Button>
          </div>
        </form>

        <p className="rounded-md bg-sem-info-bg p-3 text-small text-sem-info-fg">
          Ponga un tope de gasto en la consola de Anthropic (console.anthropic.com): así, aunque algo falle, el cobro nunca pasa de ese valor.
        </p>
        <p className="text-small text-ink-2">{AVISO_IA}</p>
      </div>
      {gate.dialog}
    </Card>
  );
}
