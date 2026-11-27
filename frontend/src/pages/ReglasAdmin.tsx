import { useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../api/client';
import { useResource } from '../api/hooks';
import { useAction } from '../api/panel';
import { Button } from '../components/ui/Button';
import { FormField, SelectInput, TextInput } from '../components/ui/FormField';
import { Card, ResourceView } from '../components/ui/PageParts';

const ENDPOINT = '/api/priorities/rules';
const DAYS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'];

interface AdminRule {
  nombre: string;
  accion: 'excluir' | 'preferir';
  categoria: string;
  dias_semana?: number[] | null;
  franja?: string | null;
  factor: number;
}
interface RulePage {
  items: AdminRule[];
  total: number;
}

function describe(r: AdminRule): string {
  const dias = r.dias_semana && r.dias_semana.length > 0 ? r.dias_semana.map((d) => DAYS[d] ?? String(d)).join(', ') : 'todos los días';
  const hora = r.franja ? ` a las ${r.franja}` : '';
  return r.accion === 'excluir'
    ? `Nunca publicar «${r.categoria}» (${dias}${hora}).`
    : `Preferir «${r.categoria}» con un peso x${r.factor} (${dias}${hora}).`;
}

function RuleForm() {
  const [nombre, setNombre] = useState('');
  const [accion, setAccion] = useState<'excluir' | 'preferir'>('excluir');
  const [categoria, setCategoria] = useState('');
  const [dias, setDias] = useState<number[]>([]);
  const [franja, setFranja] = useState('');
  const [factor, setFactor] = useState('2');
  const [err, setErr] = useState<string>();
  const save = useAction<AdminRule>({
    run: (b) => api.put(ENDPOINT, b),
    invalidate: ['priority-rules'],
    okTitle: 'Regla guardada',
    okMessage: 'La IA no puede cambiarla: solo usted.',
    errorTitle: 'No se pudo guardar la regla',
    onDone: () => {
      setNombre('');
      setCategoria('');
      setDias([]);
      setFranja('');
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const f = Number(factor.replace(',', '.'));
    if (!nombre.trim()) return setErr('Póngale un nombre a la regla (por ejemplo, «Sin ofertas los domingos»).');
    if (!categoria.trim()) return setErr('Escriba la categoría a la que aplica.');
    if (franja && !/^([01]\d|2[0-3]):[0-5]\d$/.test(franja)) return setErr('La hora debe ir como 08:30.');
    if (accion === 'preferir' && !(f >= 1 && f <= 10)) return setErr('El peso de preferencia va de 1 a 10.');
    setErr(undefined);
    save.mutate({
      nombre: nombre.trim(),
      accion,
      categoria: categoria.trim(),
      dias_semana: dias.length ? [...dias].sort() : null,
      franja: franja || null,
      factor: accion === 'preferir' ? f : 2,
    });
  };
  return (
    <form onSubmit={submit} noValidate className="space-y-4 border-t border-line pt-4" aria-label="Nueva regla">
      <h3 className="text-h3 font-semibold text-ink">Agregar o actualizar una regla</h3>
      <div className="grid gap-3 md:grid-cols-3">
        <FormField label="Nombre de la regla" hint="Si ya existe, se actualiza.">
          {(p) => <TextInput {...p} maxLength={150} value={nombre} onChange={(e) => setNombre(e.target.value)} />}
        </FormField>
        <FormField label="Qué hacer">
          {(p) => (
            <SelectInput {...p} value={accion} onChange={(e) => setAccion(e.target.value as 'excluir' | 'preferir')}>
              <option value="excluir">Excluir (nunca publicar)</option>
              <option value="preferir">Preferir (publicar más)</option>
            </SelectInput>
          )}
        </FormField>
        <FormField label="Categoría">
          {(p) => <TextInput {...p} maxLength={100} value={categoria} onChange={(e) => setCategoria(e.target.value)} />}
        </FormField>
      </div>
      <fieldset>
        <legend className="mb-1 text-small font-semibold text-ink">Días (si no marca ninguno, aplica todos)</legend>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          {DAYS.map((d, i) => (
            <label key={d} className="flex min-h-touch items-center gap-2 text-base text-ink">
              <input
                type="checkbox"
                className="h-5 w-5 accent-[var(--color-primary)]"
                checked={dias.includes(i)}
                onChange={(e) => setDias((cur) => (e.target.checked ? [...cur, i] : cur.filter((x) => x !== i)))}
              />
              {d}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="grid gap-3 md:grid-cols-3">
        <FormField label="Hora de la franja (opcional)" hint="Con formato 08:30.">
          {(p) => <TextInput {...p} inputMode="numeric" placeholder="08:30" value={franja} onChange={(e) => setFranja(e.target.value)} className="num" />}
        </FormField>
        {accion === 'preferir' ? (
          <FormField label="Peso de preferencia (1 a 10)">
            {(p) => <TextInput {...p} inputMode="decimal" value={factor} onChange={(e) => setFactor(e.target.value)} className="num" />}
          </FormField>
        ) : null}
      </div>
      {err ? (
        <p role="alert" className="text-small font-semibold text-sem-error-fg">
          {err}
        </p>
      ) : null}
      <Button type="submit" loading={save.isPending} loadingLabel="Guardando...">
        Guardar regla
      </Button>
    </form>
  );
}

/** Reglas del administrador (P-17): protegidas, la IA nunca las modifica. */
export function ReglasAdminCard() {
  const q = useResource<RulePage>('priority-rules', ENDPOINT);
  return (
    <Card title="Reglas del administrador" className="mt-8">
      <p className="mb-4 max-w-prose text-base text-ink-2">
        Reglas que solo usted puede cambiar. La IA las respeta siempre y nunca las modifica.
      </p>
      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        fallback="cards"
        notConnected={{ title: 'Las reglas aún no están conectadas', description: 'Falta conectar las reglas con el programa.', motif: 'carrete' }}
        empty={{ title: 'Todavía no hay reglas', description: 'Cree la primera con el formulario de abajo.', motif: 'carrete' }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <ul aria-label="Reglas del administrador" className="divide-y divide-line rounded-lg border border-line">
            {d.items.map((r) => (
              <li key={r.nombre} className="p-3">
                <p className="text-base font-semibold text-ink">{r.nombre}</p>
                <p className="text-small text-ink-2">{describe(r)}</p>
              </li>
            ))}
          </ul>
        )}
      </ResourceView>
      <RuleForm />
    </Card>
  );
}
