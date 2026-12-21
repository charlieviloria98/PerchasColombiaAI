import { Info } from 'lucide-react';
import { api } from '../../api/client';
import { useResource } from '../../api/hooks';
import { useAction } from '../../api/panel';
import type { RecommendationsResponse } from '../../api/panel';
import { Button } from '../../components/ui/Button';
import { ResourceView } from '../../components/ui/PageParts';
import { SimulatorBadge } from '../../components/ui/SimulatorBadge';
import { AVISO_IA } from '../../legal/avisos';
import { formatDateTime } from '../../lib/format';

export const AVISO_CORRELACION =
  'Correlación no es causalidad: estas observaciones muestran asociaciones entre los datos, no demuestran que un cambio sea la causa de un resultado. Úselas como ideas para probar.';

const CONF = { baja: 'Confianza baja', media: 'Confianza media', alta: 'Confianza alta' } as const;
const CONF_CLS = {
  baja: 'bg-sem-aviso-bg text-sem-aviso-fg',
  media: 'bg-sem-info-bg text-sem-info-fg',
  alta: 'bg-sem-exito-bg text-sem-exito-fg',
} as const;

/** Recomendaciones de la IA con sus datos de soporte y el aviso de correlación. */
export function Recomendaciones() {
  const q = useResource<RecommendationsResponse>('analytics-recommendations', '/api/analytics/recommendations');
  const gen = useAction<void, RecommendationsResponse>({
    run: () => api.post<RecommendationsResponse>('/api/analytics/recommendations/generate'),
    invalidate: ['analytics-recommendations', 'analytics-proposals'],
    errorTitle: 'No se pudieron generar las recomendaciones',
    okTitle: 'Recomendaciones actualizadas',
  });

  return (
    <div className="space-y-5">
      <div role="note" className="flex items-start gap-3 rounded-lg border border-[color-mix(in_srgb,var(--color-primary)_14%,transparent)] bg-primary-soft p-4 text-base text-ink">
        <Info size={20} aria-hidden="true" className="mt-0.5 shrink-0 text-brand-fg" />
        <div className="space-y-1">
          <p className="font-semibold">{AVISO_CORRELACION}</p>
          <p className="text-small text-ink-2">{AVISO_IA}</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={() => gen.mutate()} loading={gen.isPending} loadingLabel="Analizando...">
          Generar recomendaciones
        </Button>
        <p className="text-small text-ink-2">Usa la IA, así que cuenta para el tope mensual de consumo.</p>
      </div>

      <ResourceView
        query={q}
        endpoint="/api/analytics/recommendations"
        fallback="cards"
        notConnected={{ title: 'Las recomendaciones aún no están conectadas', description: 'Falta conectar la analítica con el programa.', motif: 'aguja' }}
        empty={{ title: 'Sin recomendaciones', description: 'Todavía no se han generado.', motif: 'aguja' }}
      >
        {(r) => (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-3 text-small text-ink-2">
              {r.simulado ? <SimulatorBadge /> : null}
              {r.generado_en ? <span>Generadas el {formatDateTime(r.generado_en)}</span> : null}
              {r.periodo ? <span>Periodo: {r.periodo}</span> : null}
              <span>
                Muestra: {r.muestra} publicaciones (mínimo {r.muestra_minima})
              </span>
            </div>
            {r.estado !== 'ok' ? (
              <p role="status" className="rounded-md bg-sem-aviso-bg p-3 text-base font-semibold text-sem-aviso-fg">
                {r.mensaje}
              </p>
            ) : null}
            {r.descartadas > 0 ? (
              <p className="text-small text-ink-2">Se descartaron {r.descartadas} sugerencias que no pasaron la revisión de seguridad.</p>
            ) : null}
            <ul className="space-y-4">
              {r.recomendaciones.map((rec) => (
                <li key={rec.titulo} className="card space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <h3 className="text-h3 font-semibold text-ink">{rec.titulo}</h3>
                    <span className={`inline-flex h-7 items-center rounded-full px-2.5 text-chip font-semibold ${CONF_CLS[rec.confianza]}`}>{CONF[rec.confianza]}</span>
                  </div>
                  <p className="text-base text-ink">{rec.propuesta}</p>
                  <div>
                    <p className="text-small font-semibold text-ink">Datos que la respaldan</p>
                    {rec.datos_de_soporte.length === 0 ? (
                      <p className="text-small text-ink-2">Sin datos de soporte.</p>
                    ) : (
                      <ul className="mt-1 list-disc space-y-0.5 pl-5 text-small text-ink-2">
                        {rec.datos_de_soporte.map((s, i) => (
                          <li key={i}>
                            <strong className="text-ink">{s.metrica}:</strong> {s.observacion}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <p className="text-small text-ink-2">
                    <strong className="text-ink">Limitaciones:</strong> {rec.limitaciones}
                  </p>
                </li>
              ))}
            </ul>
            <p className="text-small text-ink-muted">{r.aviso}</p>
          </div>
        )}
      </ResourceView>
    </div>
  );
}
