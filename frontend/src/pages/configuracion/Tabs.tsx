import { useEffect, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api, userMessage } from '../../api/client';
import { useResource } from '../../api/hooks';
import type { BackupInfo, Page } from '../../api/types';
import { Button } from '../../components/ui/Button';
import { ConfirmDialog } from '../../components/ui/ConfirmDialog';
import { DataTable } from '../../components/ui/DataTable';
import type { Column } from '../../components/ui/DataTable';
import { FormField, SelectInput, Switch } from '../../components/ui/FormField';
import { MoneyInput } from '../../components/ui/MoneyInput';
import { ResourceView } from '../../components/ui/PageParts';
import { useToast } from '../../components/ui/Toast';
import { formatBytes, formatCOP, formatDateTime } from '../../lib/format';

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

interface Budget {
  semanal_cop: number | null;
  usado_cop?: number;
}

function BudgetForm({ initial }: { initial: Budget }) {
  const [v, setV] = useState<number | null>(initial.semanal_cop);
  const [err, setErr] = useState<string>();
  useEffect(() => setV(initial.semanal_cop), [initial]);
  const save = useSave<{ semanal_cop: number }>('/api/settings/budget', 'settings-budget', 'El presupuesto semanal quedó guardado.');
  const dirty = v !== initial.semanal_cop;
  return (
    <form
      noValidate
      className="card max-w-xl space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (v === null) return setErr('Escriba el presupuesto semanal en pesos.');
        setErr(undefined);
        save.mutate({ semanal_cop: v });
      }}
    >
      <FormField label="Presupuesto semanal de publicidad" hint="La IA no gastará más de esto por semana. La semana empieza el lunes." error={err}>
        {(p) => <MoneyInput {...p} value={v} onValueChange={setV} />}
      </FormField>
      {initial.usado_cop !== undefined ? <p className="text-small text-ink-2">Usado esta semana: {formatCOP(initial.usado_cop)}</p> : null}
      <SaveBar dirty={dirty} pending={save.isPending} />
    </form>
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

interface MasterDoc {
  version: string | null;
  estado: 'valido' | 'con_errores' | 'sin_cargar';
  validado_en?: string | null;
  errores?: string[];
}

export function MasterDocTab() {
  const q = useResource<MasterDoc>('master-document', '/api/master-document');
  return (
    <ResourceView
      query={q}
      endpoint="/api/master-document"
      fallback="cards"
      notConnected={{ title: 'El documento maestro aún no está conectado', description: 'Falta conectar el documento maestro con el programa.' }}
      empty={{ title: 'Sin documento maestro', description: 'Cuando se cargue, aquí verá su versión y si pasó la validación.' }}
    >
      {(d) => (
        <div className="card max-w-xl space-y-3">
          <p className="text-base text-ink">
            Versión vigente: <strong>{d.version ?? 'ninguna'}</strong>
          </p>
          <p className="text-base text-ink">
            Validación:{' '}
            <strong>{d.estado === 'valido' ? 'Correcto' : d.estado === 'con_errores' ? 'Con errores' : 'Sin cargar'}</strong>
            {d.validado_en ? ` (${formatDateTime(d.validado_en)})` : ''}
          </p>
          {d.errores && d.errores.length > 0 ? (
            <ul className="list-disc space-y-1 pl-5 text-base text-sem-error-fg">
              {d.errores.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          ) : null}
        </div>
      )}
    </ResourceView>
  );
}

/* ---------- Respaldos ---------- */

export function BackupsTab() {
  const toast = useToast();
  const qc = useQueryClient();
  const q = useResource<Page<BackupInfo>>('backups', '/api/backups');
  const [target, setTarget] = useState<BackupInfo | null>(null);

  const create = useMutation({
    mutationFn: () => api.post('/api/backups'),
    onSuccess: () => {
      toast.push({ tone: 'exito', title: 'Respaldo creado', message: 'Lo comprobamos y está completo.' });
      void qc.invalidateQueries({ queryKey: ['backups'] });
    },
    onError: (err) => toast.push({ tone: 'error', title: 'No se pudo crear el respaldo', message: userMessage(err) }),
  });
  const validate = useMutation({
    mutationFn: (id: string) => api.post(`/api/backups/${encodeURIComponent(id)}/validate`),
    onSuccess: () => {
      toast.push({ tone: 'exito', title: 'Respaldo comprobado' });
      void qc.invalidateQueries({ queryKey: ['backups'] });
    },
    onError: (err) => toast.push({ tone: 'error', title: 'No se pudo comprobar', message: userMessage(err) }),
  });
  const restore = useMutation({
    mutationFn: (id: string) => api.post(`/api/backups/${encodeURIComponent(id)}/restore`, { confirmacion: 'RESTAURAR' }),
    onSuccess: () => {
      setTarget(null);
      toast.push({
        tone: 'aviso',
        title: 'Respaldo restaurado',
        message: 'Revise las conexiones: las credenciales no se restauran.',
      });
      void qc.invalidateQueries();
    },
    onError: (err) => {
      setTarget(null);
      toast.push({ tone: 'error', title: 'No se pudo restaurar', message: userMessage(err) });
    },
  });

  const columns: Column<BackupInfo>[] = [
    { key: 'fecha', header: 'Fecha', cell: (b) => formatDateTime(b.creado_en) },
    { key: 'tamano', header: 'Tamaño', align: 'right', cell: (b) => formatBytes(b.tamano_bytes) },
    { key: 'valido', header: 'Comprobación', cell: (b) => (b.valido === null ? 'Sin comprobar' : b.valido ? 'Completo' : 'Con problemas') },
    {
      key: 'acciones',
      header: 'Acciones',
      cell: (b) => (
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" className="px-3 text-small" onClick={() => validate.mutate(b.id)}>
            Comprobar
          </Button>
          <Button variant="danger" className="px-3 text-small" onClick={() => setTarget(b)}>
            Restaurar
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Button loading={create.isPending} loadingLabel="Creando respaldo..." onClick={() => create.mutate()}>
          Crear respaldo ahora
        </Button>
      </div>
      <ResourceView
        query={q}
        endpoint="/api/backups"
        notConnected={{ title: 'Los respaldos aún no están conectados', description: 'Falta conectar los respaldos con el programa.', motif: 'rollo' }}
        empty={{ title: 'Todavía no hay respaldos', description: 'Cree el primero con el botón "Crear respaldo ahora".', motif: 'rollo' }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <DataTable
            caption="Respaldos"
            columns={columns}
            rows={d.items}
            getRowKey={(b) => b.id}
            renderCard={(b) => (
              <div className="space-y-2">
                <p className="text-base font-semibold">{formatDateTime(b.creado_en)}</p>
                <p className="text-small text-ink-2">{formatBytes(b.tamano_bytes)}</p>
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" className="px-3 text-small" onClick={() => validate.mutate(b.id)}>
                    Comprobar
                  </Button>
                  <Button variant="danger" className="px-3 text-small" onClick={() => setTarget(b)}>
                    Restaurar
                  </Button>
                </div>
              </div>
            )}
          />
        )}
      </ResourceView>
      <ConfirmDialog
        open={target !== null}
        tone="danger"
        title="¿Restaurar este respaldo?"
        description={
          target
            ? `Va a reemplazar los datos actuales por los del respaldo del ${formatDateTime(target.creado_en)}. Se creará primero una copia de lo actual por seguridad. Esto puede tardar unos minutos.`
            : ''
        }
        keeps="Las credenciales no se restauran: habrá que revisar las conexiones de las redes y de Drive."
        confirmLabel="Restaurar respaldo"
        requireText="RESTAURAR"
        busy={restore.isPending}
        onConfirm={() => target && restore.mutate(target.id)}
        onCancel={() => setTarget(null)}
      />
    </div>
  );
}

/* ---------- Competencia e Informes (listas) ---------- */

interface Competitor {
  id: string;
  nombre: string;
  enlace?: string | null;
  nota?: string | null;
}

export function CompetitorsTab() {
  const q = useResource<Page<Competitor>>('competitors', '/api/competitors');
  return (
    <ResourceView
      query={q}
      endpoint="/api/competitors"
      fallback="cards"
      notConnected={{ title: 'La competencia aún no está conectada', description: 'Falta conectar el registro de competencia con el programa.', motif: 'rollo' }}
      empty={{
        title: 'Todavía no hay competidores registrados',
        description: 'Registre a mano los enlaces públicos. Lo que no esté disponible públicamente no se estima.',
        motif: 'rollo',
      }}
      isEmpty={(d) => d.items.length === 0}
    >
      {(d) => (
        <ul className="card divide-y divide-line">
          {d.items.map((c) => (
            <li key={c.id} className="py-3">
              <p className="text-base font-semibold text-ink">{c.nombre}</p>
              {c.enlace ? <p className="break-all font-mono text-[0.875rem] text-ink-2">{c.enlace}</p> : null}
              <p className="text-small text-ink-2">{c.nota ?? 'No disponible públicamente. No lo estimamos.'}</p>
            </li>
          ))}
        </ul>
      )}
    </ResourceView>
  );
}

interface Report {
  id: string;
  tipo: 'semanal' | 'mensual';
  periodo: string;
  creado_en: string;
}

export function ReportsTab() {
  const q = useResource<Page<Report>>('reports', '/api/reports');
  return (
    <ResourceView
      query={q}
      endpoint="/api/reports"
      fallback="cards"
      notConnected={{ title: 'Los informes aún no están conectados', description: 'Falta conectar los informes con el programa. Solo se leen en este panel.', motif: 'bastidor' }}
      empty={{ title: 'Todavía no hay informes', description: 'El primer informe semanal aparece cuando haya publicaciones con datos.', motif: 'bastidor' }}
      isEmpty={(d) => d.items.length === 0}
    >
      {(d) => (
        <ul className="card divide-y divide-line">
          {d.items.map((r) => (
            <li key={r.id} className="py-3">
              <p className="text-base font-semibold capitalize text-ink">
                Informe {r.tipo}: {r.periodo}
              </p>
              <p className="text-small text-ink-2">Generado el {formatDateTime(r.creado_en)}</p>
            </li>
          ))}
        </ul>
      )}
    </ResourceView>
  );
}

/* ---------- Notificaciones ---------- */

interface NotifSettings {
  errores: boolean;
  presupuesto: boolean;
  resumen_semanal: boolean;
}

function NotifForm({ initial }: { initial: NotifSettings }) {
  const [v, setV] = useState(initial);
  useEffect(() => setV(initial), [initial]);
  const save = useSave<NotifSettings>('/api/settings/notifications', 'settings-notifications', 'Las notificaciones quedaron guardadas.');
  const dirty = JSON.stringify(v) !== JSON.stringify(initial);
  const rows: { key: keyof NotifSettings; label: string }[] = [
    { key: 'errores', label: 'Avisarme cuando una publicación falle' },
    { key: 'presupuesto', label: 'Avisarme al llegar al 80 % del presupuesto o del tope de IA' },
    { key: 'resumen_semanal', label: 'Avisarme cuando esté listo el informe semanal' },
  ];
  return (
    <form
      className="card max-w-xl space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate(v);
      }}
    >
      {rows.map((r) => (
        <div key={r.key} className="flex flex-wrap items-center justify-between gap-3">
          <p className="min-w-[12rem] flex-1 text-base text-ink">{r.label}</p>
          <Switch label={r.label} checked={v[r.key]} onChange={(val) => setV((cur) => ({ ...cur, [r.key]: val }))} />
        </div>
      ))}
      <SaveBar dirty={dirty} pending={save.isPending} />
    </form>
  );
}

export function NotificationsTab() {
  const q = useResource<NotifSettings>('settings-notifications', '/api/settings/notifications');
  return (
    <ResourceView
      query={q}
      endpoint="/api/settings/notifications"
      fallback="cards"
      notConnected={{ title: 'Las notificaciones aún no están conectadas', description: 'Falta conectar este ajuste con el programa.' }}
      empty={{ title: 'Sin preferencias', description: 'Todavía no hay preferencias de notificación.' }}
    >
      {(d) => <NotifForm initial={d} />}
    </ResourceView>
  );
}
