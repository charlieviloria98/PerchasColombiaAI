import { Link } from 'react-router-dom';
import { CalendarClock, CircleAlert, Megaphone, Send, Sparkles } from 'lucide-react';
import { useResource } from '../api/hooks';
import type { DashboardSummary } from '../api/types';
import { PostCard } from '../components/PostParts';
import { DashboardAvisos } from '../components/dashboard/DashboardAvisos';
import { WeeklyBars } from '../components/charts/LazyCharts';
import { Button } from '../components/ui/Button';
import { KpiCard } from '../components/ui/KpiCard';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { HealthList } from '../components/layout/SystemHealth';
import { formatCOP } from '../lib/format';

const ENDPOINT = '/api/dashboard/summary';

export default function Dashboard() {
  const q = useResource<DashboardSummary>('dashboard', ENDPOINT, undefined, { refetchInterval: 60_000 });
  const d = q.data;
  const nothing = q.isError ? 'Sin datos: falta conectar el resumen.' : undefined;
  const failed = d?.fallidas_por_revisar ?? 0;

  return (
    <>
      <PageHeader title="Dashboard" description="Lo que pasa hoy con sus publicaciones, de un vistazo." />

      <DashboardAvisos />

      <section aria-label="Indicadores" className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3 xl:grid-cols-5">
        <KpiCard
          label="Publicaciones de hoy"
          value={d ? d.publicaciones_hoy : null}
          loading={q.isLoading}
          context={nothing}
          icon={<Send size={17} />}
        />
        <KpiCard
          label="Programadas esta semana"
          value={d ? d.programadas_semana : null}
          loading={q.isLoading}
          context={nothing}
          icon={<CalendarClock size={17} />}
        />
        <KpiCard
          label="Fallidas por revisar"
          value={d ? failed : null}
          loading={q.isLoading}
          href="/errores"
          alert={failed > 0}
          context={failed > 0 ? 'Requieren revisión' : nothing}
          icon={<CircleAlert size={17} />}
        />
        <KpiCard
          label="Consumo de IA del mes"
          value={d ? formatCOP(d.consumo_ia_mes_cop) : null}
          loading={q.isLoading}
          context={nothing}
          icon={<Sparkles size={17} />}
        />
        <div className="col-span-2 lg:col-span-1">
          <KpiCard
            label="Publicidad usada (semana)"
            value={d ? formatCOP(d.presupuesto_publicidad_usado_cop) : null}
            loading={q.isLoading}
            context={d ? `de ${formatCOP(d.presupuesto_publicidad_semanal_cop)}` : nothing}
            icon={<Megaphone size={17} />}
          />
        </div>
      </section>

      <div className="mt-8 grid gap-6 lg:grid-cols-2">
        <Card title="Estado del sistema">
          <HealthList />
        </Card>

        <Card title="Próximas publicaciones">
          <ResourceView
            query={q}
            endpoint={ENDPOINT}
            fallback="cards"
            notConnected={{
              title: 'Aquí verá lo próximo que sale',
              description: 'Falta conectar el resumen del Dashboard con el programa. Cuando esté listo, verá las siguientes publicaciones.',
            }}
            empty={{
              title: 'No hay publicaciones próximas',
              description: 'Todavía no hay nada programado. Puede generar la programación o publicar una manualmente.',
              action: (
                <Link to="/publicar">
                  <Button variant="secondary" tabIndex={-1}>
                    Publicar manualmente
                  </Button>
                </Link>
              ),
            }}
            isEmpty={(s) => s.proximas.length === 0}
          >
            {(s) => (
              <ul className="divide-y divide-line">
                {s.proximas.map((p) => (
                  <li key={p.id} className="py-3">
                    <PostCard post={p} />
                  </li>
                ))}
              </ul>
            )}
          </ResourceView>
        </Card>

        <Card title="Publicaciones de la semana" className="lg:col-span-2">
          <ResourceView
            query={q}
            endpoint={ENDPOINT}
            fallback="cards"
            notConnected={{ title: 'Gráfica sin datos', description: 'Falta conectar el resumen del Dashboard con el programa.', motif: 'bastidor' }}
            empty={{ title: 'Sin publicaciones esta semana', description: 'Cuando se publique algo, verá aquí cuántas salieron por día.', motif: 'bastidor' }}
            isEmpty={(s) => s.por_dia.length === 0 || s.por_dia.every((x) => x.publicadas === 0)}
          >
            {(s) => <WeeklyBars data={s.por_dia} />}
          </ResourceView>
        </Card>

        <Card title="Informes semanal y mensual" className="lg:col-span-2">
          <p className="text-base text-ink-2">
            Los informes se generan y se leen solo en este panel. Revíselos o genere uno nuevo en{' '}
            <Link to="/configuracion/informes" className="font-semibold text-primary underline decoration-1 underline-offset-[3px]">
              Configuración, Informes
            </Link>
            .
          </p>
        </Card>
      </div>
    </>
  );
}
