import { useState } from 'react';
import { useResource } from '../../api/hooks';
import type { MetricsResponse } from '../../api/panel';
import { DataTable } from '../../components/ui/DataTable';
import type { Column } from '../../components/ui/DataTable';
import { FilterBar, ResourceView } from '../../components/ui/PageParts';
import { FormField, SelectInput } from '../../components/ui/FormField';
import { KpiCard } from '../../components/ui/KpiCard';
import { SimulatorBadge } from '../../components/ui/SimulatorBadge';
import { formatNumber } from '../../lib/format';

const GROUPS = [
  { id: 'red', label: 'Por red social' },
  { id: 'categoria', label: 'Por categoría' },
  { id: 'franja', label: 'Por franja horaria' },
  { id: 'tipo', label: 'Foto o video' },
  { id: 'campana', label: 'Por campaña' },
];
const METRICS: { key: string; label: string }[] = [
  { key: 'alcance', label: 'Alcance' },
  { key: 'interacciones', label: 'Interacciones' },
  { key: 'guardados', label: 'Guardados' },
  { key: 'comentarios', label: 'Comentarios' },
  { key: 'compartidos', label: 'Compartidos' },
  { key: 'vistas', label: 'Vistas' },
  { key: 'clics', label: 'Clics' },
];

const num = (v: unknown): string => (typeof v === 'number' ? formatNumber(v) : 'Sin dato');

function trendOf(pct: number | null | undefined): { trend?: 'sube' | 'baja' | 'igual'; context: string } {
  if (pct === null || pct === undefined) return { context: 'Sin periodo anterior con qué comparar' };
  if (pct === 0) return { trend: 'igual', context: 'igual que el periodo anterior' };
  return { trend: pct > 0 ? 'sube' : 'baja', context: `${Math.abs(pct)} % ${pct > 0 ? 'más' : 'menos'} que el periodo anterior` };
}

/** Métricas con filtros: totales con comparación y tabla agrupada. */
export function Metricas() {
  const [por, setPor] = useState('red');
  const [periodo, setPeriodo] = useState<'semana' | 'mes'>('semana');
  const [anterior, setAnterior] = useState(false);
  const q = useResource<MetricsResponse>('analytics-metrics', '/api/analytics/metrics', { por, periodo, anterior });

  const columns: Column<MetricsResponse['grupos'][number]>[] = [
    { key: 'clave', header: 'Grupo', cell: (g) => <span className="font-semibold capitalize">{g.clave.replace(/_/g, ' ')}</span> },
    { key: 'pub', header: 'Publicaciones', align: 'right', cell: (g) => formatNumber(g.publicaciones) },
    { key: 'dat', header: 'Con datos', align: 'right', cell: (g) => formatNumber(g.con_datos) },
    ...METRICS.slice(0, 4).map((m) => ({ key: m.key, header: m.label, align: 'right' as const, cell: (g: MetricsResponse['grupos'][number]) => num(g[m.key]) })),
    {
      key: 'tasa',
      header: 'Tasa de interacción',
      align: 'right',
      cell: (g) => (g.tasa_interaccion === null ? 'Sin dato' : `${(g.tasa_interaccion * 100).toFixed(1)} %`),
    },
  ];

  return (
    <div className="space-y-5">
      <FilterBar label="Filtros de métricas">
        <FormField label="Agrupar">
          {(p) => (
            <SelectInput {...p} value={por} onChange={(e) => setPor(e.target.value)}>
              {GROUPS.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.label}
                </option>
              ))}
            </SelectInput>
          )}
        </FormField>
        <FormField label="Periodo">
          {(p) => (
            <SelectInput {...p} value={periodo} onChange={(e) => setPeriodo(e.target.value as 'semana' | 'mes')}>
              <option value="semana">Esta semana</option>
              <option value="mes">Este mes</option>
            </SelectInput>
          )}
        </FormField>
        <label className="flex min-h-touch items-center gap-2 text-base text-ink">
          <input type="checkbox" className="h-5 w-5 accent-[var(--color-primary)]" checked={anterior} onChange={(e) => setAnterior(e.target.checked)} />
          Ver el periodo anterior
        </label>
      </FilterBar>

      <ResourceView
        query={q}
        endpoint="/api/analytics/metrics"
        fallback="cards"
        notConnected={{ title: 'Las métricas aún no están conectadas', description: 'Falta conectar la analítica con el programa.', motif: 'bastidor' }}
        empty={{ title: 'Todavía no hay métricas', description: 'Aparecen cuando haya publicaciones con datos de alcance e interacciones.', motif: 'bastidor' }}
        isEmpty={(d) => d.grupos.length === 0}
      >
        {(d) => (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-base text-ink">
                Periodo: <strong>{d.periodo.etiqueta}</strong> ({d.periodo.inicio} a {d.periodo.fin})
              </p>
              {d.simulado ? <SimulatorBadge /> : null}
            </div>
            {d.simulado ? <p className="text-small text-ink-2">Estas cifras vienen del simulador: no son datos reales de las redes.</p> : null}
            <section aria-label="Totales" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {METRICS.slice(0, 4).map((m) => {
                const t = trendOf(d.comparacion[`${m.key}_pct`]);
                return <KpiCard key={m.key} label={m.label} value={num(d.totales[m.key])} trend={t.trend} context={t.context} />;
              })}
            </section>
            <DataTable
              caption="Métricas agrupadas"
              columns={columns}
              rows={d.grupos}
              getRowKey={(g) => g.clave}
              renderCard={(g) => (
                <div className="space-y-1">
                  <p className="text-base font-semibold capitalize">{g.clave.replace(/_/g, ' ')}</p>
                  <p className="text-small text-ink-2">
                    {g.publicaciones} publicaciones, {g.con_datos} con datos
                  </p>
                  <p className="text-small text-ink-2">
                    Alcance {num(g.alcance)} · Interacciones {num(g.interacciones)} · Clics {num(g.clics)}
                  </p>
                </div>
              )}
            />
            <p className="text-small text-ink-muted">«Sin dato» significa que la red no entregó la cifra; no se estima.</p>
          </div>
        )}
      </ResourceView>
    </div>
  );
}
