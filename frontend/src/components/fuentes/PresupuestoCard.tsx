import { useState } from 'react';
import type { FormEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { userMessage } from '../../api/client';
import { fuentesApi } from '../../api/fuentes';
import type { FuentesPresupuesto } from '../../api/fuentes';
import { Button } from '../ui/Button';
import { useCodeGate } from '../ui/CodeGate';
import { FormField, TextInput } from '../ui/FormField';
import { Card } from '../ui/PageParts';
import { useToast } from '../ui/Toast';

const usd = (n: number) => `US$ ${n.toFixed(2)}`;

/** Presupuesto mensual de lectura. Subirlo pide código; bajarlo no. */
export function PresupuestoCard({ presupuesto }: { presupuesto: FuentesPresupuesto }) {
  const [valor, setValor] = useState(String(presupuesto.limite_usd));
  const [err, setErr] = useState<string | undefined>();
  const [saving, setSaving] = useState(false);
  const gate = useCodeGate();
  const toast = useToast();
  const qc = useQueryClient();

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const n = Number(valor.replace(',', '.'));
    if (!Number.isFinite(n) || n <= 0 || n > 1000) {
      setErr('Escriba un valor en dólares mayor que 0.');
      return;
    }
    setErr(undefined);
    setSaving(true);
    void gate
      .attempt('subir_presupuesto_fuentes', (codigo) => fuentesApi.guardarPresupuesto(n, codigo), {
        confirmLabel: 'Guardar presupuesto',
        onSuccess: () => {
          toast.push({ tone: 'exito', title: 'Presupuesto guardado' });
          void qc.invalidateQueries({ queryKey: ['fuentes'] });
        },
        onError: (e2) => toast.push({ tone: 'error', title: 'No se pudo guardar el presupuesto', message: userMessage(e2) }),
      })
      .finally(() => setSaving(false));
  };

  return (
    <Card title="Presupuesto de lectura del mes">
      <p className="text-base text-ink">
        Gastado en {presupuesto.mes}: <strong>{usd(presupuesto.gastado_usd)}</strong> de {usd(presupuesto.limite_usd)}
      </p>
      {presupuesto.pausado ? (
        <p role="status" className="mt-1 text-base font-semibold text-sem-error-fg">
          Lectura en pausa: se alcanzó el presupuesto del mes.
        </p>
      ) : null}
      <form onSubmit={submit} noValidate className="mt-3 flex flex-wrap items-end gap-3" aria-label="Cambiar presupuesto de lectura">
        <FormField label="Presupuesto mensual (US$)" hint="El valor es una estimación; concílielo en el panel de ScrapeCreators." error={err}>
          {(p) => <TextInput {...p} inputMode="decimal" value={valor} onChange={(e) => setValor(e.target.value)} />}
        </FormField>
        <Button type="submit" variant="secondary" loading={saving} loadingLabel="Guardando...">
          Guardar presupuesto
        </Button>
      </form>
      {gate.dialog}
    </Card>
  );
}
