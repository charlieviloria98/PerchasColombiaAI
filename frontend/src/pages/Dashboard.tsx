import { Link } from 'react-router-dom';
import { ArrowRight, CalendarClock, CircleAlert, FileText, Send, Sparkles } from 'lucide-react';
import { useSession } from '../api/auth';
import { usePendingApprovalCount } from '../api/approvals';
import { useResource } from '../api/hooks';
import { NETWORK_LABELS } from '../api/types';
import type { DashboardSummary, Post } from '../api/types';
import { postTitle } from '../components/PostParts';
import { DashboardAvisos } from '../components/dashboard/DashboardAvisos';
import { WeeklyBars } from '../components/charts/LazyCharts';
import { HealthList } from '../components/layout/SystemHealth';
import { Button } from '../components/ui/Button';
import { KpiCard, KpiStrip } from '../components/ui/KpiCard';
import { NetworkBadge } from '../components/ui/NetworkBadge';
import { PageHeader, ResourceView } from '../components/ui/PageParts';
import { SimulatorBadge } from '../components/ui/SimulatorBadge';
import { StatusChip } from '../components/ui/StatusChip';
import { bogotaDateKey, keyToDate, timeOnly, todayKey, addDays } from '../lib/dates';
import { cn, formatCOP } from '../lib/format';

const ENDPOINT = '/api/dashboard/summary';

/** «Buenos días / Buenas tardes / Buenas noches» según la hora de Bogotá. */
function greeting(now = new Date()): string {
  const h = Number(new Intl.DateTimeFormat('en-US', { timeZone: 'America/Bogota', hour: 'numeric', hour12: false }).format(now)) % 24;
  if (h < 12) return 'Buenos días';
  if (h < 19) return 'Buenas tardes';
  return 'Buenas noches';
}

/** «Hoy», «Mañana» o «jue. 24». */
function dayLabel(iso?: string | null): string {
  const k = iso ? bogotaDateKey(iso) : '';
  if (!k) return '';
  const today = todayKey();
  if (k === today) return 'Hoy';
  if (k === addDays(today, 1)) return 'Mañana';
  return new Intl.DateTimeFormat('es-CO', { weekday: 'short', day: 'numeric' }).format(keyToDate(k));
}

/** Frase de estado con la voz de REDXORIA: qué pasa y qué hacer, sin alarmar. */
function pulse(d: DashboardSummary | undefined, pending: number): { text: string; tone: 'ok' | 'aviso' | 'error' } {
  if (!d) return { text: 'REDXORIA está revisando sus publicaciones…', tone: 'ok' };
  const failed = d.fallidas_por_revisar;
  if (failed > 0) {
    return {
      text: failed === 1 ? 'Una publicación no salió. Revísela en Errores; lo demás sigue su curso.' : `${failed} publicaciones no salieron. Revíselas en Errores; lo demás sigue su curso.`,
      tone: 'error',
    };
  }
  if (pending > 0) {
    return {
      text: pending === 1 ? 'Una publicación espera su aprobación. Sin su visto bueno no sale.' : `${pending} publicaciones esperan su aprobación. Sin su visto bueno no salen.`,
      tone: 'aviso',
    };
  }
  if (d.publicaciones_hoy > 0) {
    return { text: `Todo en orden. Hoy salen ${d.publicaciones_hoy === 1 ? '1 publicación' : `${d.publicaciones_hoy} publicaciones`} a su hora.`, tone: 'ok' };
  }
  return { text: 'Todo en orden. No hay publicaciones para hoy.', tone: 'ok' };
}

const PULSE_DOT = { ok: 'bg-sem-exito-fg', aviso: 'bg-sem-aviso-fg', error: 'bg-sem-error-fg' } as const;

export default function Dashboard() {
  const q = useResource<DashboardSummary>('dashboard', ENDPOINT, undefined, { refetchInterval: 60_000 });
  const pending = usePendingApprovalCount();
  const name = useSession().data?.usuario.nombre?.trim().split(/\s+/)[0];
  const d = q.data;
  const nothing = q.isError ? 'Sin datos: falta conectar el resumen.' : undefined;
  const failed = d?.fallidas_por_revisar ?? 0;
  const serie = d?.por_dia.map((x) => x.publicadas) ?? [];
  const semana = serie.reduce((a, b) => a + b, 0);
  const status = pulse(d, pending);
  const usado = d?.presupuesto_publicidad_usado_cop ?? 0;
  const tope = d?.presupuesto_publicidad_semanal_cop ?? 0;
  const pct = tope > 0 ? Math.min(100, Math.round((usado / tope) * 100)) : 0;
  const fecha = new Intl.DateTimeFormat('es-CO', { timeZone: 'America/Bogota', weekday: 'long', day: 'numeric', month: 'long' }).format(new Date());

  return (
    <>
      <PageHeader
        eyebrow={fecha}
        title="Dashboard"
        description={`${greeting()}${name ? `, ${name}` : ''}. Esto es lo que pasa hoy con sus publicaciones.`}
        actions={
          pending > 0 ? (
            <Link to="/aprobaciones" className="btn-link-primary">
              Revisar {pending === 1 ? '1 publicación' : `${pending} publicaciones`}
              <ArrowRight size={18} aria-hidden="true" />
            </Link>
          ) : (
            <Link to="/publicar" className="btn-link-secondary">
              Publicar manualmente
            </Link>
          )
        }
      />

      <p
        className={cn(
          'mb-6 -mt-3 flex items-start gap-3 rounded-md border px-4 py-3 text-base',
          status.tone === 'ok' && 'border-line bg-surface text-ink-2',
          status.tone === 'aviso' && 'border-[color-mix(in_srgb,var(--sem-aviso-fg)_28%,transparent)] bg-sem-aviso-bg text-ink',
          status.tone === 'error' && 'border-[color-mix(in_srgb,var(--sem-error-fg)_30%,transparent)] bg-sem-error-bg text-ink',
        )}
      >
        <span aria-hidden="true" className="relative mt-[7px] inline-flex h-2.5 w-2.5 shrink-0">
          <span className={cn('absolute -inset-[3px] rounded-full opacity-25', PULSE_DOT[status.tone])} />
          <span className={cn('relative h-2.5 w-2.5 rounded-full', PULSE_DOT[status.tone])} />
        </span>
        <span>
          <span className="wordmark mr-2 text-eyebrow text-ink-muted">REDXORIA</span>
          {status.text}
          {status.tone === 'error' ? (
            <Link to="/errores" className="ml-2 font-semibold text-brand-fg underline decoration-1 underline-offset-[3px]">
              Ir a Errores
            </Link>
          ) : null}
        </span>
      </p>

      <DashboardAvisos />

      <KpiStrip label="Indicadores">
        <KpiCard
          label="Publicaciones de hoy"
          value={d ? d.publicaciones_hoy : null}
          loading={q.isLoading}
          context={d ? (serie.length > 1 ? `${semana} publicadas en ${serie.length} días` : undefined) : nothing}
          spark={serie}
          sparkLabel={`Publicadas por día, últimos ${serie.length} días`}
          icon={<Send />}
        />
        <KpiCard
          label="Programadas esta semana"
          value={d ? d.programadas_semana : null}
          loading={q.isLoading}
          context={d ? 'Salen solas a su hora' : nothing}
          icon={<CalendarClock />}
        />
        <KpiCard
          label="Fallidas por revisar"
          value={d ? failed : null}
          loading={q.isLoading}
          href="/errores"
          alert={failed > 0}
          context={failed > 0 ? 'Requieren revisión' : d ? 'Nada pendiente' : nothing}
          icon={<CircleAlert />}
        />
        <KpiCard
          label="Consumo de IA del mes"
          value={d ? formatCOP(d.consumo_ia_mes_cop) : null}
          loading={q.isLoading}
          context={d ? 'Textos y propuestas' : nothing}
          icon={<Sparkles />}
        />
      </KpiStrip>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <section aria-labelledby="dash-proximas" className="card lg:col-span-2">
          <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
            <h2 id="dash-proximas" className="text-h3 font-semibold text-ink">
              Próximas publicaciones
            </h2>
            <Link to="/calendario" className="inline-flex min-h-touch items-center gap-1 text-small font-semibold text-brand-fg hover:underline">
              Ver calendario
              <ArrowRight size={16} aria-hidden="true" />
            </Link>
          </div>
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
              motif: 'calendario',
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
              <ol className="-mx-2">
                {s.proximas.map((p) => (
                  <UpcomingRow key={p.id} post={p} />
                ))}
              </ol>
            )}
          </ResourceView>
        </section>

        <section aria-labelledby="dash-estado" className="card">
          <h2 id="dash-estado" className="text-h3 font-semibold text-ink">
            Estado del sistema
          </h2>
          <div className="mt-2">
            <HealthList dense />
          </div>
          <div className="mt-5 border-t border-line pt-5">
            <h3 className="text-small font-semibold text-ink-2">Publicidad usada (semana)</h3>
            {q.isLoading ? (
              <div className="skeleton mt-3 h-8 w-32" />
            ) : (
              <>
                <p className="mt-2 flex flex-wrap items-baseline gap-x-2">
                  <span className="num font-display text-h2 font-semibold text-ink">{d ? formatCOP(usado) : '—'}</span>
                  {d ? <span className="num text-small text-ink-2">de {formatCOP(tope)}</span> : null}
                </p>
                {d && tope > 0 ? (
                  <div
                    role="meter"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={pct}
                    aria-label={`Presupuesto de publicidad usado: ${pct} %`}
                    className="mt-3 h-2 overflow-hidden rounded-full bg-surface-3"
                  >
                    <div
                      className={cn('h-full rounded-full', pct >= 90 ? 'bg-sem-aviso-fg' : 'bg-brand')}
                      style={{ width: `${Math.max(pct, 2)}%` }}
                    />
                  </div>
                ) : null}
                <p className="mt-2 text-small text-ink-muted">{d ? (tope > 0 ? `${pct} % del tope semanal` : 'Sin tope semanal definido') : nothing}</p>
              </>
            )}
          </div>
        </section>

        <section aria-labelledby="dash-semana" className="card lg:col-span-3">
          <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
            <h2 id="dash-semana" className="text-h3 font-semibold text-ink">
              Publicaciones de la semana
            </h2>
            {d && serie.length > 0 ? <p className="num text-small text-ink-2">{semana} en total</p> : null}
          </div>
          <ResourceView
            query={q}
            endpoint={ENDPOINT}
            fallback="cards"
            notConnected={{ title: 'Gráfica sin datos', description: 'Falta conectar el resumen del Dashboard con el programa.', motif: 'bastidor' }}
            empty={{ title: 'Sin publicaciones esta semana', description: 'Cuando se publique algo, verá aquí cuántas salieron por día.', motif: 'historial' }}
            isEmpty={(s) => s.por_dia.length === 0 || s.por_dia.every((x) => x.publicadas === 0)}
          >
            {(s) => <WeeklyBars data={s.por_dia} />}
          </ResourceView>
        </section>
      </div>

      <p className="mt-6 flex items-start gap-2 text-small text-ink-2">
        <FileText size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-ink-muted" />
        <span>
          Los informes semanal y mensual se generan y se leen solo en este panel. Revíselos o genere uno nuevo en{' '}
          <Link to="/configuracion/informes" className="font-semibold text-brand-fg underline decoration-1 underline-offset-[3px]">
            Configuración, Informes
          </Link>
          .
        </span>
      </p>
    </>
  );
}

/** Fila de la lista «Próximas»: día y hora en columna fija, red, título y estado. */
function UpcomingRow({ post }: { post: Post }) {
  const when = post.programada_para ?? post.publicada_en;
  return (
    <li className="grid grid-cols-[4.5rem_1fr] items-start gap-3 rounded-md px-2 py-3 transition-colors duration-fast hover:bg-overlay-hover sm:grid-cols-[5.5rem_1fr_auto] sm:items-center">
      <p className="leading-tight">
        <span className="block text-small font-semibold text-ink first-letter:uppercase">{dayLabel(when)}</span>
        <span className="num block text-small text-ink-muted">{timeOnly(when)}</span>
      </p>
      <div className="min-w-0">
        <p className="flex min-w-0 items-center gap-2">
          <NetworkBadge red={post.red} />
          <span className="truncate text-base font-semibold text-ink">{postTitle(post)}</span>
        </p>
        <p className="mt-0.5 flex flex-wrap items-center gap-2 pl-7 text-small text-ink-2">
          {NETWORK_LABELS[post.red]}
          {post.campana ? <span>· {post.campana}</span> : null}
          {post.simulado ? <span className="max-sm:hidden"><SimulatorBadge /></span> : null}
        </p>
      </div>
      <div className="col-start-2 pl-7 sm:col-start-auto sm:pl-0">
        <StatusChip status={post.estado} externalId={post.external_id} />
      </div>
    </li>
  );
}
