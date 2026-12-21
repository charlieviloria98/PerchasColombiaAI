import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, userMessage } from '../api/client';
import { useResource } from '../api/hooks';
import type { Schedule } from '../api/types';
import { Button } from '../components/ui/Button';
import { useCodeGate } from '../components/ui/CodeGate';
import { FormField, TextInput } from '../components/ui/FormField';
import { PageHeader, ResourceView } from '../components/ui/PageParts';
import { useToast } from '../components/ui/Toast';

const ENDPOINT = '/api/schedule';
const MIN = '05:00';
const MAX = '23:00';
const RANGE_MSG = 'Escriba una hora entre las 5:00 a. m. y las 11:00 p. m.';

function ScheduleForm({ initial }: { initial: Schedule }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [manana, setManana] = useState(initial.manana);
  const [tarde, setTarde] = useState(initial.tarde);
  const [errors, setErrors] = useState<{ manana?: string; tarde?: string }>({});
  useEffect(() => {
    setManana(initial.manana);
    setTarde(initial.tarde);
  }, [initial]);
  const dirty = manana !== initial.manana || tarde !== initial.tarde;

  const check = (v: string) => (!v ? 'Escriba la hora.' : v < MIN || v > MAX ? RANGE_MSG : undefined);

  const gate = useCodeGate();
  const [saving, setSaving] = useState(false);
  // Cambiar horarios es una acción crítica (F7-04): si el programa pide código, se abre el diálogo.
  const saveNow = async () => {
    setSaving(true);
    await gate.attempt('cambiar_horarios', (codigo) => api.put(ENDPOINT, { manana, tarde, ...(codigo ? { codigo } : {}) }), {
      confirmLabel: 'Guardar horarios',
      onSuccess: () => {
        toast.push({ tone: 'exito', title: 'Listo', message: 'Los horarios quedaron guardados.' });
        void qc.invalidateQueries({ queryKey: ['schedule'] });
      },
      onError: (err) => toast.push({ tone: 'error', title: 'No se pudieron guardar los horarios', message: userMessage(err) }),
    });
    setSaving(false);
  };

  return (
    <form
      noValidate
      className="card max-w-xl space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        const next = { manana: check(manana), tarde: check(tarde) };
        setErrors(next);
        if (!next.manana && !next.tarde) void saveNow();
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <FormField label="Franja de la mañana" error={errors.manana}>
          {(p) => (
            <TextInput
              {...p}
              type="time"
              value={manana}
              onChange={(e) => setManana(e.target.value)}
              onBlur={() => setErrors((x) => ({ ...x, manana: check(manana) }))}
            />
          )}
        </FormField>
        <FormField label="Franja de la tarde" error={errors.tarde}>
          {(p) => (
            <TextInput
              {...p}
              type="time"
              value={tarde}
              onChange={(e) => setTarde(e.target.value)}
              onBlur={() => setErrors((x) => ({ ...x, tarde: check(tarde) }))}
            />
          )}
        </FormField>
      </div>
      <p className="text-small text-ink-2">Zona horaria: {initial.zona_horaria}. No se puede cambiar.</p>
      <div className="flex items-center justify-end gap-3">
        {dirty ? <span className="text-small font-semibold text-sem-aviso-fg">Cambios sin guardar</span> : null}
        <Button type="submit" disabled={!dirty} loading={saving} loadingLabel="Guardando...">
          Guardar cambios
        </Button>
      </div>
      {gate.dialog}
    </form>
  );
}

export default function Horarios() {
  const q = useResource<Schedule>('schedule', ENDPOINT);
  return (
    <>
      <PageHeader eyebrow="Sistema" title="Horarios y frecuencia" description="Dos franjas diarias de publicación: una en la mañana y otra en la tarde." />
      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        fallback="cards"
        notConnected={{
          title: 'Los horarios aún no están conectados',
          description: 'Falta conectar los horarios con el programa. Cuando esté listo, podrá editar las dos franjas diarias.',
          motif: 'bastidor',
        }}
        empty={{ title: 'Sin horarios definidos', description: 'Defina las franjas de la mañana y de la tarde.', motif: 'bastidor' }}
      >
        {(d) => <ScheduleForm initial={d} />}
      </ResourceView>
    </>
  );
}
