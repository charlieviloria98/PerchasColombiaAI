import { useState } from 'react';
import { Download } from 'lucide-react';
import { api } from '../../api/client';
import { useResource } from '../../api/hooks';
import type { Page } from '../../api/types';
import { useAction } from '../../api/panel';
import type { Report, ReportDetail } from '../../api/panel';
import { Button } from '../../components/ui/Button';
import { FormField, SelectInput } from '../../components/ui/FormField';
import { Card, ResourceView } from '../../components/ui/PageParts';
import { SimulatorBadge } from '../../components/ui/SimulatorBadge';
import { formatDateTime } from '../../lib/format';

function Detail({ id }: { id: number }) {
  const q = useResource<ReportDetail>('report-detail', `/api/reports/${id}`);
  return (
    <ResourceView
      query={q}
      endpoint={`/api/reports/${id}`}
      fallback="cards"
      notConnected={{ title: 'El informe no está disponible', description: 'Falta conectar los informes con el programa.' }}
      empty={{ title: 'Informe vacío', description: 'Este informe no tiene contenido.' }}
    >
      {(r) => (
        <div className="space-y-3">
          {r.contenido.simulado ? <SimulatorBadge /> : null}
          {r.contenido.resumen && r.contenido.resumen.length > 0 ? (
            <ul className="list-disc space-y-1 pl-5 text-base text-ink">
              {r.contenido.resumen.map((l, i) => (
                <li key={i}>{l}</li>
              ))}
            </ul>
          ) : (
            <p className="text-base text-ink-2">Este informe no trae resumen. Descargue el CSV para ver las cifras.</p>
          )}
          {r.contenido.aviso ? <p className="rounded-md bg-sem-info-bg p-3 text-small font-semibold text-sem-info-fg">{r.contenido.aviso}</p> : null}
        </div>
      )}
    </ResourceView>
  );
}

/** Informes semanales y mensuales con exportación a CSV. */
export function Informes() {
  const [tipo, setTipo] = useState<'' | 'semanal' | 'mensual'>('');
  const [open, setOpen] = useState<number | null>(null);
  const [genTipo, setGenTipo] = useState<'semanal' | 'mensual'>('semanal');
  const q = useResource<Page<Report>>('reports', '/api/reports', { tipo, page_size: 50 });
  const gen = useAction<{ tipo: 'semanal' | 'mensual'; regenerar: boolean }, Report>({
    run: (b) => api.post<Report>('/api/reports/generate', b),
    invalidate: ['reports'],
    okTitle: 'Informe listo',
    okMessage: (r) => `Informe ${r.tipo} de ${r.periodo}.`,
    errorTitle: 'No se pudo generar el informe',
    onDone: (r) => setOpen(r.id),
  });

  return (
    <div className="space-y-5">
      <Card title="Generar un informe ahora">
        <p className="mb-3 text-small text-ink-2">El programa genera solo el semanal y el mensual cada día a las 6:10 a. m. Aquí puede pedirlos al instante.</p>
        <div className="flex flex-wrap items-end gap-3">
          <FormField label="Tipo de informe">
            {(p) => (
              <SelectInput {...p} value={genTipo} onChange={(e) => setGenTipo(e.target.value as 'semanal' | 'mensual')}>
                <option value="semanal">Semanal (última semana terminada)</option>
                <option value="mensual">Mensual (último mes terminado)</option>
              </SelectInput>
            )}
          </FormField>
          <Button onClick={() => gen.mutate({ tipo: genTipo, regenerar: false })} loading={gen.isPending} loadingLabel="Generando...">
            Generar informe
          </Button>
          <Button variant="secondary" onClick={() => gen.mutate({ tipo: genTipo, regenerar: true })} disabled={gen.isPending}>
            Volver a generarlo
          </Button>
        </div>
      </Card>

      <div className="flex flex-wrap items-end gap-3">
        <FormField label="Mostrar">
          {(p) => (
            <SelectInput {...p} value={tipo} onChange={(e) => setTipo(e.target.value as '' | 'semanal' | 'mensual')}>
              <option value="">Todos los informes</option>
              <option value="semanal">Solo semanales</option>
              <option value="mensual">Solo mensuales</option>
            </SelectInput>
          )}
        </FormField>
      </div>

      <ResourceView
        query={q}
        endpoint="/api/reports"
        fallback="cards"
        notConnected={{ title: 'Los informes aún no están conectados', description: 'Falta conectar los informes con el programa.', motif: 'bastidor' }}
        empty={{ title: 'Todavía no hay informes', description: 'El primer informe aparece cuando termine una semana con publicaciones. También puede generarlo arriba.', motif: 'bastidor' }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <ul className="space-y-3">
            {d.items.map((r) => (
              <li key={r.id} className="card">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="text-base font-semibold capitalize text-ink">
                      Informe {r.tipo}: {r.periodo}
                    </p>
                    <p className="text-small text-ink-2">Generado el {formatDateTime(r.creado_en)}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button variant="secondary" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>
                      {open === r.id ? 'Ocultar' : 'Ver informe'}
                      {' '}<span className="sr-only">{r.tipo} {r.periodo}</span>
                    </Button>
                    <a
                      href={`/api/reports/${r.id}/export.csv`}
                      download
                      className="inline-flex min-h-touch items-center justify-center gap-2 rounded-md border border-line bg-surface px-5 shadow-soft transition-colors duration-fast hover:border-line-strong text-base font-semibold text-ink hover:bg-surface-3"
                    >
                      <Download size={16} aria-hidden="true" />
                      Exportar CSV{' '}<span className="sr-only">{r.tipo} {r.periodo}</span>
                    </a>
                  </div>
                </div>
                {open === r.id ? (
                  <div className="mt-4 border-t border-line pt-4">
                    <Detail id={r.id} />
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </ResourceView>
    </div>
  );
}
