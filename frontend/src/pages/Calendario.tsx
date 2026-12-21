import { useEffect, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { ChevronLeft, ChevronRight, Sparkle } from 'lucide-react';
import { useResource } from '../api/hooks';
import { NETWORK_LABELS, NETWORKS } from '../api/types';
import type { CalendarResponse, Post } from '../api/types';
import { PostPreviewPanel } from '../components/calendario/PostPreviewPanel';
import { ProposalsSection } from '../components/calendario/ProposalsSection';
import { postTitle } from '../components/PostParts';
import { NetworkBadge, NetworkDot } from '../components/ui/NetworkBadge';
import { PageHeader, ResourceView } from '../components/ui/PageParts';
import { StatusChip, isAssisted, statusText } from '../components/ui/StatusChip';
import { cn } from '../lib/format';
import { addDays, addMonths, bogotaDateKey, keyToDate, longDay, rangeLabel, timeOnly, todayKey, visibleDays } from '../lib/dates';
import type { CalendarView } from '../lib/dates';
import { useMediaQuery } from '../lib/hooks';

const ENDPOINT = '/api/calendar';
const VIEWS: { id: CalendarView; label: string }[] = [
  { id: 'mes', label: 'Mes' },
  { id: 'semana', label: 'Semana' },
  { id: 'lista', label: 'Lista' },
];
const WEEKDAYS = ['lun.', 'mar.', 'mié.', 'jue.', 'vie.', 'sáb.', 'dom.'];

/** Hora en 24 h para las píldoras (cabe en la celda y no es ambigua): «16:00». */
const time24 = (iso?: string | null) => {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime())
    ? new Intl.DateTimeFormat('es-CO', { timeZone: 'America/Bogota', hour: '2-digit', minute: '2-digit', hour12: false }).format(d)
    : '';
};
const when = (p: Post) => p.programada_para ?? p.publicada_en;
const stateWord = (p: Post) => (p.estado === 'publicado' && isAssisted(p.external_id) ? 'Listo para publicar a mano' : statusText(p.estado));

export default function Calendario() {
  const isDesktop = useMediaQuery('(min-width: 768px)', true);
  const [viewChoice, setViewChoice] = useState<CalendarView | null>(null);
  const view: CalendarView = viewChoice ?? (isDesktop ? 'mes' : 'lista');
  const [anchor, setAnchor] = useState(todayKey());
  const [selected, setSelected] = useState<string | null>(null);
  const [focusDay, setFocusDay] = useState<string | null>(null);
  const [preview, setPreview] = useState<Post | null>(null);
  const pendingFocus = useRef<string | null>(null);

  const days = useMemo(() => visibleDays(view === 'lista' ? 'mes' : view, anchor), [view, anchor]);
  const from = days[0] as string;
  const to = days[days.length - 1] as string;
  const q = useResource<CalendarResponse>('calendar', ENDPOINT, { desde: from, hasta: to });

  // Foco en el día al que se llegó con las flechas (después de renderizar, por si cambió el período).
  useEffect(() => {
    const el = pendingFocus.current ? document.querySelector<HTMLButtonElement>('[data-day="' + pendingFocus.current + '"]') : null;
    if (el) {
      el.focus();
      pendingFocus.current = null;
    }
  });

  const onDayKeyDown = (e: KeyboardEvent<HTMLButtonElement>, d: string) => {
    const step: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
    const delta = step[e.key];
    if (delta !== undefined) {
      e.preventDefault();
      const next = addDays(d, delta);
      if (!days.includes(next)) setAnchor(next);
      setFocusDay(next);
      pendingFocus.current = next;
    } else if (e.key === 'Escape' && selected) {
      e.preventDefault();
      setSelected(null);
    }
  };

  const move = (dir: -1 | 1) =>
    setAnchor((a) => (view === 'semana' ? addDays(a, dir * 7) : addMonths(a, dir)));

  const byDay = useMemo(() => {
    const m = new Map<string, Post[]>();
    for (const p of q.data?.items ?? []) {
      const k = bogotaDateKey(p.programada_para ?? p.publicada_en ?? '');
      if (!k) continue;
      m.set(k, [...(m.get(k) ?? []), p]);
    }
    return m;
  }, [q.data]);
  const commercial = useMemo(() => new Map((q.data?.fechas_comerciales ?? []).map((c) => [c.fecha, c.nombre])), [q.data]);

  const today = todayKey();
  const month = keyToDate(anchor).getMonth();
  const label = rangeLabel(view === 'lista' ? 'mes' : view, anchor);
  const perCell = view === 'semana' ? 8 : 3;

  return (
    <>
      <PageHeader
        eyebrow="Hoy"
        title="Calendario"
        description="Qué sale y cuándo. La semana empieza el lunes. Zona horaria: America/Bogota."
      />

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <div className="inline-flex items-center overflow-hidden rounded-md border border-line-strong bg-surface-2">
            <button
              type="button"
              aria-label="Anterior"
              onClick={() => move(-1)}
              className="inline-flex min-h-touch min-w-touch items-center justify-center text-ink-2 transition-colors duration-fast hover:bg-surface-3 hover:text-ink"
            >
              <ChevronLeft size={20} aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={() => setAnchor(todayKey())}
              className="min-h-touch border-x border-line px-4 text-base font-semibold text-ink transition-colors duration-fast hover:bg-surface-3"
            >
              Hoy
            </button>
            <button
              type="button"
              aria-label="Siguiente"
              onClick={() => move(1)}
              className="inline-flex min-h-touch min-w-touch items-center justify-center text-ink-2 transition-colors duration-fast hover:bg-surface-3 hover:text-ink"
            >
              <ChevronRight size={20} aria-hidden="true" />
            </button>
          </div>
          <p className="min-w-0 truncate font-display text-h2 font-semibold text-ink first-letter:uppercase" aria-live="polite">
            {label}
          </p>
        </div>
        <div role="group" aria-label="Vista del calendario" className="inline-flex gap-1 rounded-md border border-line bg-surface p-1">
          {VIEWS.map((v) => (
            <button
              key={v.id}
              type="button"
              aria-pressed={view === v.id}
              onClick={() => setViewChoice(v.id)}
              className={cn(
                'min-h-[36px] rounded-[6px] px-4 text-small font-semibold transition-[background-color,color] duration-fast',
                view === v.id ? 'bg-surface-3 text-ink shadow-[inset_0_-2px_0_var(--color-brand)]' : 'text-ink-2 hover:bg-overlay-hover hover:text-ink',
              )}
            >
              {v.label}
            </button>
          ))}
        </div>
      </div>

      <ul aria-label="Colores de las redes" className="mb-4 flex flex-wrap gap-x-5 gap-y-2 text-small text-ink-2">
        {NETWORKS.map((n) => (
          <li key={n} className="flex items-center gap-2">
            <NetworkBadge red={n} size={16} />
            {NETWORK_LABELS[n]}
          </li>
        ))}
      </ul>

      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        fallback="cards"
        notConnected={{
          title: 'El calendario aún no está conectado',
          description: 'Falta conectar el calendario con el programa. Cuando esté listo, verá aquí las publicaciones programadas y las fechas comerciales.',
          motif: 'calendario',
        }}
        empty={{
          title: 'Esta semana no hay publicaciones programadas',
          description: 'Puede generar la programación o publicar una manualmente.',
          motif: 'calendario',
        }}
      >
        {(data) => {
          const none = data.items.length === 0;
          const upcoming = [...data.items]
            .filter((p) => (bogotaDateKey(when(p) ?? '') || '') >= today)
            .sort((a, b) => String(when(a)).localeCompare(String(when(b))))
            .slice(0, 6);
          return (
            <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
              <div className="min-w-0">
                {none ? (
                  <p className="mb-3 rounded-md border border-line bg-surface px-4 py-3 text-small text-ink-2">
                    No hay publicaciones programadas en este período. Puede generar la programación o publicar una manualmente.
                  </p>
                ) : null}
                {view === 'lista' ? (
                  <ol className="overflow-hidden rounded-lg border border-line bg-surface">
                    {days
                      .filter((d) => (byDay.get(d)?.length ?? 0) > 0)
                      .map((d) => (
                        <li key={d} className="border-t border-line first:border-t-0">
                          <h3 className="flex items-center gap-2 bg-surface-2 px-4 py-2 text-small font-semibold text-ink-2 first-letter:uppercase">
                            {d === today ? <span className="rounded-full bg-primary px-2 py-0.5 text-chip text-primary-on">Hoy</span> : null}
                            <span className="first-letter:uppercase">{longDay(d)}</span>
                          </h3>
                          <ul className="divide-y divide-line">
                            {(byDay.get(d) ?? []).map((p) => (
                              <li key={p.id}>
                                <AgendaItem post={p} onOpen={setPreview} />
                              </li>
                            ))}
                          </ul>
                        </li>
                      ))}
                  </ol>
                ) : (
                  <div role="group" aria-label={`Calendario de ${rangeLabel(view, anchor)}`} className="overflow-hidden rounded-lg border border-line bg-surface shadow-card">
                    <div className="grid grid-cols-7 border-b border-line bg-surface-2" aria-hidden="true">
                      {WEEKDAYS.map((w, i) => (
                        <div key={w} className={cn('px-2 py-2 text-center text-eyebrow font-semibold uppercase', i >= 5 ? 'text-ink-muted' : 'text-ink-2')}>
                          {w}
                        </div>
                      ))}
                    </div>
                    <div className="grid grid-cols-7">
                      {days.map((d, idx) => {
                        const posts = byDay.get(d) ?? [];
                        const fecha = commercial.get(d);
                        const isToday = d === today;
                        const isSel = d === selected;
                        const rovingDay = focusDay && days.includes(focusDay) ? focusDay : selected && days.includes(selected) ? selected : days.includes(today) ? today : days[0];
                        const dim = view === 'mes' && keyToDate(d).getMonth() !== month;
                        const past = d < today;
                        return (
                          <div
                            key={d}
                            className={cn(
                              'relative border-line',
                              idx % 7 !== 0 && 'border-l',
                              idx >= 7 && 'border-t',
                              view === 'semana' ? 'min-h-[16rem]' : 'min-h-[3.5rem] md:min-h-[7rem]',
                              (idx % 7 >= 5) && !isSel && 'bg-[color-mix(in_srgb,var(--color-surface-2)_45%,transparent)]',
                            )}
                          >
                            {/* El botón del día cubre toda la celda; las píldoras van encima (no anidadas). */}
                            <button
                              type="button"
                              aria-pressed={isSel}
                              data-day={d}
                              tabIndex={d === rovingDay ? 0 : -1}
                              onKeyDown={(e) => onDayKeyDown(e, d)}
                              onClick={() => setSelected(d)}
                              className={cn(
                                'absolute inset-0 flex flex-col items-center p-1.5 text-left transition-colors duration-fast md:items-start',
                                isSel ? 'bg-overlay-selected shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--color-brand)_55%,transparent)]' : 'hover:bg-overlay-hover',
                                dim && 'text-ink-muted',
                              )}
                            >
                              <span
                                className={cn(
                                  'num inline-flex h-7 min-w-7 items-center justify-center rounded-full px-1 text-small',
                                  isToday ? 'bg-primary font-bold text-primary-on' : past && !dim ? 'font-medium text-ink-2' : 'font-medium',
                                )}
                              >
                                <span className="sr-only">{longDay(d)}, </span>
                                {keyToDate(d).getDate()}
                              </span>
                              {posts.length ? <span className="sr-only">, {posts.length} publicaciones</span> : null}
                              {/* Móvil: solo puntos de color por red. */}
                              {posts.length ? (
                                <span aria-hidden="true" className="mt-1 flex gap-0.5 md:hidden">
                                  {posts.slice(0, 3).map((p) => (
                                    <NetworkDot key={p.id} red={p.red} className="h-1.5 w-1.5" />
                                  ))}
                                </span>
                              ) : null}
                            </button>

                            <div className="pointer-events-none relative z-[1] hidden space-y-1 px-1.5 pb-1.5 pt-9 md:block">
                              {fecha ? (
                                <span title={fecha} className="flex items-center gap-1 truncate rounded-sm px-1 text-[0.75rem] font-semibold text-brand-fg">
                                  <Sparkle size={12} aria-hidden="true" className="shrink-0" />
                                  <span className="truncate">{fecha}</span>
                                </span>
                              ) : null}
                              {posts.slice(0, perCell).map((p) => (
                                <PostPill key={p.id} post={p} onOpen={setPreview} />
                              ))}
                              {posts.length > perCell ? (
                                <span className="block px-1 text-chip font-semibold text-ink-2">+{posts.length - perCell} más</span>
                              ) : null}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>

              <aside aria-labelledby="cal-dia" className="card h-fit lg:sticky lg:top-20">
                <p className="eyebrow mb-1">{selected ? 'Día seleccionado' : 'Lo que viene'}</p>
                <h2 id="cal-dia" className="text-h3 font-semibold text-ink first-letter:uppercase">
                  {selected ? longDay(selected) : 'Próximas publicaciones'}
                </h2>
                {selected ? (
                  <>
                    {commercial.get(selected) ? (
                      <p className="mt-2 flex items-center gap-1.5 text-small font-semibold text-brand-fg">
                        <Sparkle size={14} aria-hidden="true" />
                        {commercial.get(selected)}
                      </p>
                    ) : null}
                    {(byDay.get(selected) ?? []).length > 0 ? (
                      <ul className="-mx-2 mt-3 divide-y divide-line">
                        {(byDay.get(selected) ?? []).map((p) => (
                          <li key={p.id}>
                            <AgendaItem post={p} onOpen={setPreview} compact />
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="mt-3 text-base text-ink-2">No hay publicaciones este día.</p>
                    )}
                  </>
                ) : upcoming.length > 0 ? (
                  <>
                    <ul className="-mx-2 mt-3 divide-y divide-line">
                      {upcoming.map((p) => (
                        <li key={p.id}>
                          <AgendaItem post={p} onOpen={setPreview} compact withDay />
                        </li>
                      ))}
                    </ul>
                    <p className="mt-3 text-small text-ink-muted">Elija un día del calendario para ver sus publicaciones.</p>
                  </>
                ) : (
                  <p className="mt-3 text-base text-ink-2">Elija un día del calendario para ver sus publicaciones.</p>
                )}
              </aside>
            </div>
          );
        }}
      </ResourceView>
      <ProposalsSection />
      <PostPreviewPanel post={preview} onClose={() => setPreview(null)} />
    </>
  );
}

/** Píldora de 22 px dentro de la celda: punto de la red, hora y título. Atajo de ratón: con teclado se usa la lista del día. */
function PostPill({ post, onOpen }: { post: Post; onOpen: (p: Post) => void }) {
  const failed = post.estado === 'fallido';
  const pending = post.estado === 'pendiente_aprobacion';
  return (
    <button
      type="button"
      tabIndex={-1}
      onClick={() => onOpen(post)}
      title={`${postTitle(post)} · ${NETWORK_LABELS[post.red]} · ${stateWord(post)}`}
      className={cn(
        'pointer-events-auto flex h-[22px] w-full items-center gap-1.5 rounded-[5px] border px-1.5 text-left text-chip transition-colors duration-fast',
        failed
          ? 'border-[color-mix(in_srgb,var(--sem-error-fg)_40%,transparent)] bg-sem-error-bg text-sem-error-fg'
          : pending
            ? 'border-dashed border-[color-mix(in_srgb,var(--st-aprobar-fg)_45%,transparent)] bg-surface text-ink hover:bg-surface-3'
            : 'border-line bg-surface-2 text-ink hover:border-line-strong hover:bg-surface-3',
      )}
    >
      <NetworkDot red={post.red} />
      <span className="num shrink-0 font-mono text-[0.6875rem] text-ink-2">{time24(when(post))}</span>
      <span className="truncate font-medium">{postTitle(post)}</span>
      <span className="sr-only">
        , {NETWORK_LABELS[post.red]}, {stateWord(post)}
      </span>
    </button>
  );
}

/** Fila de agenda (lista del día, «Lo que viene» y vista Lista): abre la vista previa con clic o Enter. */
function AgendaItem({ post, onOpen, compact, withDay }: { post: Post; onOpen: (p: Post) => void; compact?: boolean; withDay?: boolean }) {
  const t = when(post);
  const k = t ? bogotaDateKey(t) : '';
  return (
    <button
      type="button"
      onClick={() => onOpen(post)}
      className={cn(
        'group flex w-full items-start gap-3 rounded-md text-left transition-colors duration-fast hover:bg-overlay-hover',
        compact ? 'min-h-touch px-2 py-2.5' : 'px-4 py-3',
      )}
    >
      <span className="w-[5.75rem] shrink-0 whitespace-nowrap leading-tight">
        {withDay && k ? (
          <span className="block text-chip font-semibold text-ink-2 first-letter:uppercase">
            {new Intl.DateTimeFormat('es-CO', { weekday: 'short', day: 'numeric' }).format(keyToDate(k))}
          </span>
        ) : null}
        <span className="num block text-small font-medium text-ink">{timeOnly(t)}</span>
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex min-w-0 items-center gap-2">
          <NetworkBadge red={post.red} size={16} />
          <span className="truncate text-base font-semibold text-ink group-hover:underline">{postTitle(post)}</span>
        </span>
        <span className="mt-1 flex flex-wrap items-center gap-2">
          <StatusChip status={post.estado} externalId={post.external_id} />
          {!compact ? <span className="text-small text-ink-2">{NETWORK_LABELS[post.red]}</span> : null}
        </span>
      </span>
      <span className="sr-only">Abrir vista previa</span>
    </button>
  );
}
