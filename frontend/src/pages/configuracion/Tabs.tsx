import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api, userMessage } from '../../api/client';
import { useResource } from '../../api/hooks';
import { useAction } from '../../api/panel';
import type { Budget } from '../../api/panel';
import { Button } from '../../components/ui/Button';
import { ConfirmationCodeDialog } from '../../components/ui/ConfirmationCodeDialog';
import { FormField, SelectInput, TextInput } from '../../components/ui/FormField';
import { MoneyInput } from '../../components/ui/MoneyInput';
import { Card, ResourceView } from '../../components/ui/PageParts';
import { useToast } from '../../components/ui/Toast';
import { MasterDocPanel } from '../../components/conexiones/MasterDocPanel';
import { AVISO_IA } from '../../legal/avisos';
import { formatCOP } from '../../lib/format';

/** Guarda con PUT y avisa con toasts. */
function useSave<T>(path: string, key: string, okMessage: string) {
  const toast = useToast();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: T) => api.put(path, body),
    onSuccess: () => {
      toast.push({ tone: 'exito', title: 'Listo', message: okMessage });
      void qc.invalidateQueries({ queryKey: [key] });
    },
    onError: (err) => toast.push({ tone: 'error', title: 'No se pudo guardar', message: userMessage(err) }),
  });
}

function SaveBar({ dirty, pending }: { dirty: boolean; pending: boolean }) {
  return (
    <div className="flex items-center justify-end gap-3">
      {dirty ? <span className="text-small font-semibold text-sem-aviso-fg">Cambios sin guardar</span> : null}
      <Button type="submit" disabled={!dirty} loading={pending} loadingLabel="Guardando...">
        Guardar cambios
      </Button>
    </div>
  );
}

/* ---------- IA ---------- */

interface AiSettings {
  proveedor: string;
  modelo: string;
  limite_mensual_cop: number | null;
}
const MODELS = [
  { id: 'claude-opus-5-5', label: 'Claude Opus 5.5 (predeterminado)' },
  { id: 'claude-sonnet-5-5', label: 'Claude Sonnet 5.5' },
  { id: 'claude-haiku-5-5', label: 'Claude Haiku 5.5' },
];

function AiForm({ initial }: { initial: AiSettings }) {
  const [modelo, setModelo] = useState(initial.modelo);
  const [limite, setLimite] = useState<number | null>(initial.limite_mensual_cop);
  const [err, setErr] = useState<string>();
  useEffect(() => {
    setModelo(initial.modelo);
    setLimite(initial.limite_mensual_cop);
  }, [initial]);
  const save = useSave<{ modelo: string; limite_mensual_cop: number }>('/api/settings/ai', 'settings-ai', 'La configuración de la IA quedó guardada.');
  const dirty = modelo !== initial.modelo || limite !== initial.limite_mensual_cop;
  return (
    <form
      noValidate
      className="card max-w-xl space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (limite === null || limite <= 0) return setErr('Escriba un tope mensual mayor a cero.');
        setErr(undefined);
        save.mutate({ modelo, limite_mensual_cop: limite });
      }}
    >
      <p className="text-base text-ink-2">
        Proveedor de IA: <strong className="text-ink">Claude (Anthropic)</strong>
      </p>
      <FormField label="Modelo">
        {(p) => (
          <SelectInput {...p} value={modelo} onChange={(e) => setModelo(e.target.value)}>
            {MODELS.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </SelectInput>
        )}
      </FormField>
      <FormField label="Tope de consumo mensual" hint="Al llegar al 80 % se le avisa; al 100 % se detiene la generación de textos nuevos." error={err}>
        {(p) => <MoneyInput {...p} value={limite} onValueChange={setLimite} />}
      </FormField>
      <p className="rounded-md bg-sem-info-bg p-3 text-small text-sem-info-fg">{AVISO_IA}</p>
      <SaveBar dirty={dirty} pending={save.isPending} />
    </form>
  );
}

export function AiTab() {
  const q = useResource<AiSettings>('settings-ai', '/api/settings/ai');
  return (
    <ResourceView
      query={q}
      endpoint="/api/settings/ai"
      fallback="cards"
      notConnected={{ title: 'La configuración de IA aún no está conectada', description: 'Falta conectar este ajuste con el programa.' }}
      empty={{ title: 'Sin configuración de IA', description: 'Todavía no se ha definido el modelo ni el tope de consumo.' }}
    >
      {(d) => <AiForm initial={d} />}
    </ResourceView>
  );
}

/* ---------- Presupuesto ---------- */

function BudgetForm({ initial }: { initial: Budget }) {
  const [v, setV] = useState<number | null>(initial.semanal_cop);
  const [err, setErr] = useState<string>();
  const [spend, setSpend] = useState<number | null>(null);
  const [note, setNote] = useState('');
  const [spendErr, setSpendErr] = useState<string>();
  useEffect(() => setV(initial.semanal_cop), [initial]);
  const save = useSave<{ semanal_cop: number }>('/api/settings/budget', 'settings-budget', 'El presupuesto semanal quedó guardado.');
  const gasto = useAction<{ monto_cop: number; nota?: string }>({
    run: (b) => api.post('/api/settings/budget/gasto', b),
    invalidate: ['settings-budget', 'dashboard'],
    okTitle: 'Gasto registrado',
    okMessage: 'Se sumó al gasto de esta semana.',
    errorTitle: 'No se pudo registrar el gasto',
    onDone: () => {
      setSpend(null);
      setNote('');
    },
  });
  const dirty = v !== initial.semanal_cop;
  const left = Math.max(0, initial.semanal_cop - initial.usado_cop);
  const pct = initial.semanal_cop > 0 ? Math.min(100, Math.round((initial.usado_cop / initial.semanal_cop) * 100)) : 0;
  return (
    <div className="max-w-xl space-y-6">
      <form
        noValidate
        className="card space-y-5"
        onSubmit={(e) => {
          e.preventDefault();
          if (v === null) return setErr('Escriba el presupuesto semanal en pesos.');
          setErr(undefined);
          save.mutate({ semanal_cop: v });
        }}
      >
        <FormField label="Presupuesto semanal de publicidad" hint="Es un tope de control: Perchas no compra anuncios, solo lleva el registro. La semana empieza el lunes." error={err}>
          {(p) => <MoneyInput {...p} value={v} onValueChange={setV} />}
        </FormField>
        <div>
          <p className="text-small text-ink-2">
            Usado esta semana: <strong className="text-ink">{formatCOP(initial.usado_cop)}</strong> de {formatCOP(initial.semanal_cop)} ({pct} %). Quedan {formatCOP(left)}.
          </p>
          <div role="progressbar" aria-label="Presupuesto usado esta semana" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} className="mt-2 h-2 overflow-hidden rounded-full bg-surface-3">
            <div className="h-full bg-primary" style={{ width: `${pct}%` }} />
          </div>
        </div>
        <SaveBar dirty={dirty} pending={save.isPending} />
      </form>

      <form
        noValidate
        className="card space-y-4"
        aria-label="Registrar un gasto"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          if (spend === null || spend <= 0) return setSpendErr('Escriba cuánto gastó, en pesos.');
          setSpendErr(undefined);
          gasto.mutate({ monto_cop: spend, ...(note.trim() ? { nota: note.trim() } : {}) });
        }}
      >
        <h3 className="text-h3 font-semibold text-ink">Registrar un gasto de la semana</h3>
        <FormField label="Monto gastado" error={spendErr}>
          {(p) => <MoneyInput {...p} value={spend} onValueChange={setSpend} />}
        </FormField>
        <FormField label="Nota (opcional)">
          {(p) => <TextInput {...p} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}
        </FormField>
        <Button type="submit" variant="secondary" loading={gasto.isPending} loadingLabel="Registrando...">
          Registrar gasto
        </Button>
      </form>
    </div>
  );
}

export function BudgetTab() {
  const q = useResource<Budget>('settings-budget', '/api/settings/budget');
  return (
    <ResourceView
      query={q}
      endpoint="/api/settings/budget"
      fallback="cards"
      notConnected={{ title: 'El presupuesto aún no está conectado', description: 'Falta conectar este ajuste con el programa.' }}
      empty={{ title: 'Sin presupuesto definido', description: 'Defina cuánto se puede gastar en publicidad por semana.' }}
    >
      {(d) => <BudgetForm initial={d} />}
    </ResourceView>
  );
}

/* ---------- Documento maestro ---------- */

export function MasterDocTab() {
  return <MasterDocPanel />;
}

/* ---------- Aprobación por publicación (F7-04 / P-31) ---------- */

interface ApprovalConfig {
  activa: boolean;
  desactivar_disponible: boolean;
}

export function ApprovalTab() {
  const q = useResource<ApprovalConfig>('approvals-config', '/api/approvals/config');
  const [open, setOpen] = useState(false);
  const refresh = ['approvals-config', 'approvals', 'approvals-count', 'settings'];
  const enable = useAction<void>({
    run: () => api.post('/api/approvals/activar'),
    invalidate: refresh,
    okTitle: 'Aprobación activada',
    okMessage: 'Cada publicación vuelve a esperar su visto bueno.',
    errorTitle: 'No se pudo activar',
  });
  const disable = async (codigo: string | undefined) => {
    await api.post('/api/approvals/desactivar', codigo ? { codigo } : {});
    setOpen(false);
    void q.refetch();
    toastRefresh();
  };
  const qc = useQueryClient();
  const toast = useToast();
  const toastRefresh = () => {
    refresh.forEach((k) => void qc.invalidateQueries({ queryKey: [k] }));
    toast.push({ tone: 'aviso', title: 'Aprobación desactivada', message: 'Las publicaciones saldrán sin su visto bueno. Puede volver a activarla cuando quiera.' });
  };

  return (
    <ResourceView
      query={q}
      endpoint="/api/approvals/config"
      fallback="cards"
      notConnected={{ title: 'La aprobación aún no está conectada', description: 'Falta conectar este ajuste con el programa.' }}
      empty={{ title: 'Sin datos', description: 'No se pudo leer el estado de la aprobación.' }}
    >
      {(c) => (
        <Card title="Aprobación por publicación" className="max-w-xl">
          <p className="text-base text-ink">
            Estado: <strong>{c.activa ? 'Activada. Cada publicación espera su visto bueno.' : 'Desactivada. Las publicaciones salen sin pedirle permiso.'}</strong>
          </p>
          <p className="mt-2 text-small text-ink-2">
            Con la aprobación activada, usted ve y aprueba cada publicación antes de que salga. Es la protección principal contra textos o precios equivocados.
          </p>
          <div className="mt-4">
            {c.activa ? (
              <Button variant="danger" onClick={() => setOpen(true)}>
                Desactivar aprobación por publicación
              </Button>
            ) : (
              <Button onClick={() => enable.mutate()} loading={enable.isPending} loadingLabel="Activando...">
                Volver a activar la aprobación
              </Button>
            )}
          </div>
          <ConfirmationCodeDialog
            open={open}
            accion="desactivar_aprobacion"
            title="¿Desactivar la aprobación por publicación?"
            description="La IA publicará en sus redes sin que usted revise antes cada texto, precio y condición."
            warning="Usted será responsable de todo lo que se publique. Si algo sale mal (un precio equivocado, una promoción vencida), ya estará en sus redes. Puede volver a activarla en cualquier momento."
            confirmLabel="Desactivar aprobación"
            onSubmit={disable}
            onClose={() => setOpen(false)}
          />
        </Card>
      )}
    </ResourceView>
  );
}
