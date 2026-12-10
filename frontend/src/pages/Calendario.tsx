import { useEffect, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useResource } from '../api/hooks';
import type { CalendarResponse, Post } from '../api/types';
import { ProposalsSection } from '../components/calendario/ProposalsSection';
import { PostCard } from '../components/PostParts';
import { Button } from '../components/ui/Button';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { StatusChip, isAssisted } from '../components/ui/StatusChip';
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

export default function Calendario() {
  const isDesktop = useMediaQuery('(min-width: 768px)', true);
  const [viewChoice, setViewChoice] = useState<CalendarView | null>(null);
  const view: CalendarView = viewChoice ?? (isDesktop ? 'mes' : 'lista');
  const [anchor, setAnchor] = useState(todayKey());
  const [selected, setSelected] = useState<string | null>(null);
  const [focusDay, setFocusDay] = useState<string | null>(null);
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

  return (
    <>
      <PageHeader
        title="Calendario"
        description="Qué sale y cuándo. La semana empieza el lunes. Zona horaria: America/Bogota."
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Button variant="secondary" aria-label="Anterior" onClick={() => move(-1)} icon={<ChevronLeft size={20} aria-hidden="true" />}>
            <span className="sr-only">Anterior</span>
          </Button>
          <Button variant="secondary" onClick={() => setAnchor(todayKey())}>
            Hoy
          </Button>
          <Button variant="secondary" aria-label="Siguiente" onClick={() => move(1)} icon={<ChevronRight size={20} aria-hidden="true" />}>
            <span className="sr-only">Siguiente</span>
          </Button>
          <p className="ml-2 font-display text-h2 font-semibold text-ink first-letter:uppercase" aria-live="polite">
            {rangeLabel(view === 'lista' ? 'mes' : view, anchor)}
          </p>
        </div>
        <div role="group" aria-label="Vista del calendario" className="inline-flex gap-1 rounded-full bg-surface-3 p-1">
          {VIEWS.map((v) => (
            <button
              key={v.id}
              type="button"
              aria-pressed={view === v.id}
              onClick={() => setViewChoice(v.id)}
              className={cn(
                'min-h-touch rounded-full px-4 text-small font-semibold transition-[background-color,color,box-shadow] duration-fast',
                view === v.id ? 'bg-surface text-primary shadow-soft' : 'text-ink-2 hover:text-ink',
              )}
            >
              {v.label}
            </button>
          ))}
        </div>
      </div>

      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        fallback="cards"
        notConnected={{
          title: 'El calendario aún no está conectado',
          description: 'Falta conectar el calendario con el programa. Cuando esté listo, verá aquí las publicaciones programadas y las fechas comerciales.',
          motif: 'bastidor',
        }}
        empty={{
          title: 'Esta semana no hay publicaciones programadas',
          description: 'Puede generar la programación o publicar una manualmente.',
          motif: 'bastidor',
        }}
      >
        {(data) => {
          const none = data.items.length === 0;
          return (
            <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
              <div>
                {none ? (
                  <p className="mb-3 rounded-md bg-surface-3 px-3 py-2 text-small text-ink-2">
                    No hay publicaciones programadas en este período. Puede generar la programación o publicar una manualmente.
                  </p>
                ) : null}
                {view === 'lista' ? (
                  <ul className="space-y-0">
                    {days
                      .filter((d) => (byDay.get(d)?.length ?? 0) > 0)
                      .map((d) => (
                        <li key={d} className="relative border-l-2 border-dashed border-line-strong pb-5 pl-5">
                          <span aria-hidden="true" className="absolute -left-[7px] top-1 h-3 w-3 rounded-full bg-primary" />
                          <h3 className="text-base font-semibold text-ink first-letter:uppercase">{longDay(d)}</h3>
                          <ul className="mt-2 space-y-2">
                            {(byDay.get(d) ?? []).map((p) => (
                              <li key={p.id} className="rounded-lg border border-line bg-surface p-3">
                                <PostCard post={p} />
                              </li>
                            ))}
                          </ul>
                        </li>
                      ))}
                  </ul>
                ) : (
                  <div role="group" aria-label={`Calendario de ${rangeLabel(view, anchor)}`} className="overflow-hidden rounded-lg border border-line bg-surface">
                    <div className="grid grid-cols-7 bg-surface-2" aria-hidden="true">
                      {WEEKDAYS.map((w) => (
                        <div key={w} className="px-2 py-2 text-center text-small font-semibold text-ink-2">
                          {w}
                        </div>
                      ))}
                    </div>
                    <div className="grid grid-cols-7">
                      {days.map((d) => {
                        const posts = byDay.get(d) ?? [];
                        const fecha = commercial.get(d);
                        const isToday = d === today;
                        const isSel = d === selected;
                        const rovingDay = focusDay && days.includes(focusDay) ? focusDay : selected && days.includes(selected) ? selected : days.includes(today) ? today : days[0];
                        const dim = view === 'mes' && keyToDate(d).getMonth() !== month;
                        return (
                          <button
                            key={d}
                            type="button"
                            aria-pressed={isSel}
                            data-day={d}
                            tabIndex={d === rovingDay ? 0 : -1}
                            onKeyDown={(e) => onDayKeyDown(e, d)}
                            onClick={() => setSelected(d)}
                            className={cn(
                              'min-h-[5.5rem] border-l border-t border-line p-1.5 text-left align-top transition-colors duration-fast',
                              isSel ? 'bg-primary-soft' : 'hover:bg-surface-2',
                              dim && 'text-ink-muted',
                            )}
                          >
                            <span
                              className={cn(
                                'inline-flex h-7 w-7 items-center justify-center rounded-full text-small',
                                isToday ? 'bg-primary font-bold text-primary-on' : 'font-medium',
                              )}
                            >
                              <span className="sr-only">{longDay(d)}, </span>
                              {keyToDate(d).getDate()}
                            </span>
                            {fecha ? (
                              <span
                                title={fecha}
                                className="mt-1 block truncate rounded-full bg-accent-soft px-2 py-0.5 text-[0.75rem] font-semibold text-accent"
                              >
                                {fecha}
                              </span>
                            ) : null}
                            {posts.slice(0, 3).map((p) => (
                              <span key={p.id} className="mt-0.5 block truncate text-chip text-ink-2">
                                {timeOnly(p.programada_para ?? p.publicada_en)} · {p.estado === 'publicado' && isAssisted(p.external_id) ? 'listo a mano' : p.estado}
                              </span>
                            ))}
                            {posts.length ? <span className="sr-only">, {posts.length} publicaciones</span> : null}
                            {posts.length > 3 ? <span className="text-chip text-ink-2">+{posts.length - 3} más</span> : null}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>

              <Card title={selected ? longDay(selected) : 'Día seleccionado'} className="h-fit">
                {selected ? (
                  (byDay.get(selected) ?? []).length > 0 ? (
                    <ul className="space-y-3">
                      {(byDay.get(selected) ?? []).map((p) => (
                        <li key={p.id} className="space-y-1">
                          <p className="text-small text-ink-2">{timeOnly(p.programada_para ?? p.publicada_en)}</p>
                          <StatusChip status={p.estado} externalId={p.external_id} />
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-base text-ink-2">No hay publicaciones este día.</p>
                  )
                ) : (
                  <p className="text-base text-ink-2">Elija un día del calendario para ver sus publicaciones.</p>
                )}
              </Card>
            </div>
          );
        }}
      </ResourceView>
      <ProposalsSection />
    </>
  );
}
