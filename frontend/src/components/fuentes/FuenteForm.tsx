import { useState } from 'react';
import type { FormEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { userMessage } from '../../api/client';
import { DESTINO_LABELS, FUENTE_CATEGORIAS, FUENTE_RED_LABELS, PERMISO_TEXTO, fuentesApi } from '../../api/fuentes';
import type { DestinoRed, FuenteRed } from '../../api/fuentes';
import { Button } from '../ui/Button';
import { useCodeGate } from '../ui/CodeGate';
import { FormField, SelectInput, TextInput } from '../ui/FormField';
import { useToast } from '../ui/Toast';

interface Draft {
  red: FuenteRed;
  cuenta: string;
  permiso: string;
  categoria: string;
  destinos: DestinoRed[];
  dias: string;
  confirmado: boolean;
}
const EMPTY: Draft = { red: 'INSTAGRAM', cuenta: '', permiso: '', categoria: 'bordados', destinos: ['instagram', 'facebook'], dias: '0', confirmado: false };

/** Alta de una fuente. La casilla de permiso es obligatoria y el alta pide código F7-04. */
export function FuenteForm() {
  const [d, setD] = useState<Draft>(EMPTY);
  const [errs, setErrs] = useState<Partial<Record<'cuenta' | 'permiso' | 'dias' | 'destinos', string>>>({});
  const [saving, setSaving] = useState(false);
  const gate = useCodeGate();
  const toast = useToast();
  const qc = useQueryClient();

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!d.confirmado) return;
    const er: typeof errs = {};
    const dias = Number(d.dias);
    if (!d.cuenta.trim()) er.cuenta = 'Escriba la cuenta (por ejemplo @cuenta) o el enlace de la página.';
    if (!d.permiso.trim()) er.permiso = 'Escriba el nombre de quien le dio el permiso.';
    if (!Number.isInteger(dias) || dias < 0 || dias > 30) er.dias = 'Escriba un número de días entre 0 y 30.';
    if (d.destinos.length === 0) er.destinos = 'Elija al menos una red donde publicar.';
    setErrs(er);
    if (Object.keys(er).length > 0) return;
    const body = {
      red: d.red,
      cuenta: d.cuenta.trim(),
      permiso_otorgado_por: d.permiso.trim(),
      categoria: d.categoria,
      redes_destino: d.destinos,
      importar_desde_dias: dias,
    };
    setSaving(true);
    void gate
      .attempt('registrar_fuente', (codigo) => fuentesApi.crear(body, codigo), {
        confirmLabel: 'Guardar fuente',
        onSuccess: () => {
          toast.push({ tone: 'exito', title: 'Fuente guardada', message: 'Perchas la leerá una vez al día. Todo lo que traiga pasa por «Por aprobar».' });
          void qc.invalidateQueries({ queryKey: ['fuentes'] });
          setD(EMPTY);
        },
        onError: (err) => toast.push({ tone: 'error', title: 'No se pudo guardar la fuente', message: userMessage(err) }),
      })
      .finally(() => setSaving(false));
  };

  const toggleDestino = (n: DestinoRed) =>
    setD((c) => ({ ...c, destinos: c.destinos.includes(n) ? c.destinos.filter((x) => x !== n) : [...c.destinos, n] }));

  return (
    <>
      <form onSubmit={submit} noValidate className="space-y-4" aria-label="Agregar fuente autorizada">
        <div className="grid gap-3 md:grid-cols-2">
          <FormField label="Red de la fuente">
            {(p) => (
              <SelectInput {...p} value={d.red} onChange={(e) => setD({ ...d, red: e.target.value as FuenteRed })}>
                {(Object.keys(FUENTE_RED_LABELS) as FuenteRed[]).map((r) => (
                  <option key={r} value={r}>
                    {FUENTE_RED_LABELS[r]}
                  </option>
                ))}
              </SelectInput>
            )}
          </FormField>
          <FormField
            label="Cuenta o enlace"
            hint={d.red === 'FACEBOOK' ? 'Enlace de la página, por ejemplo https://www.facebook.com/nombre' : 'Nombre de la cuenta, por ejemplo @nombre'}
            error={errs.cuenta}
          >
            {(p) => <TextInput {...p} maxLength={200} value={d.cuenta} onChange={(e) => setD({ ...d, cuenta: e.target.value })} />}
          </FormField>
          <FormField label="¿Quién le dio el permiso?" hint="Nombre de la persona o negocio titular de la cuenta. Guarde el mensaje en que le dio el permiso." error={errs.permiso}>
            {(p) => <TextInput {...p} maxLength={120} value={d.permiso} onChange={(e) => setD({ ...d, permiso: e.target.value })} />}
          </FormField>
          <FormField label="Categoría">
            {(p) => (
              <SelectInput {...p} value={d.categoria} onChange={(e) => setD({ ...d, categoria: e.target.value })}>
                {Object.entries(FUENTE_CATEGORIAS).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </SelectInput>
            )}
          </FormField>
          <FormField label="Importar desde (días atrás, 0 a 30)" hint="0 significa solo lo que publique de hoy en adelante." error={errs.dias}>
            {(p) => (
              <TextInput {...p} type="number" inputMode="numeric" min={0} max={30} value={d.dias} onChange={(e) => setD({ ...d, dias: e.target.value })} />
            )}
          </FormField>
        </div>

        <fieldset className="space-y-1" aria-describedby={errs.destinos ? 'fuente-destinos-err' : undefined}>
          <legend className="text-small font-semibold text-ink">Redes donde publicar</legend>
          <div className="flex flex-wrap gap-x-5">
            {(Object.keys(DESTINO_LABELS) as DestinoRed[]).map((n) => (
              <label key={n} className="flex min-h-touch items-center gap-2 text-base text-ink">
                <input type="checkbox" className="h-5 w-5" checked={d.destinos.includes(n)} onChange={() => toggleDestino(n)} />
                {DESTINO_LABELS[n]}
              </label>
            ))}
          </div>
          {errs.destinos ? (
            <p id="fuente-destinos-err" className="text-small font-semibold text-sem-error-fg">
              {errs.destinos}
            </p>
          ) : null}
        </fieldset>

        <label className="flex items-start gap-2 text-base text-ink">
          <input type="checkbox" className="mt-1 h-5 w-5 shrink-0" checked={d.confirmado} onChange={(e) => setD({ ...d, confirmado: e.target.checked })} />
          <span>{PERMISO_TEXTO}</span>
        </label>

        <Button type="submit" disabled={!d.confirmado} loading={saving} loadingLabel="Guardando...">
          Guardar
        </Button>
      </form>
      {gate.dialog}
    </>
  );
}
