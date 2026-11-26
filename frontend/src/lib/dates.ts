/** Fechas del calendario. Zona fija America/Bogota (UTC-5, sin horario de verano). */

const TZ = 'America/Bogota';

/** YYYY-MM-DD en hora de Bogotá para un instante ISO. */
export function bogotaDateKey(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat('en-CA', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit' }).format(d);
}

export function todayKey(now: Date = new Date()): string {
  return bogotaDateKey(now.toISOString());
}

export function keyToDate(key: string): Date {
  const [y, m, d] = key.split('-').map(Number);
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1, 12, 0, 0);
}

export function dateToKey(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

export function addDays(key: string, n: number): string {
  const d = keyToDate(key);
  d.setDate(d.getDate() + n);
  return dateToKey(d);
}

/** Lunes de la semana de `key`. */
export function startOfWeek(key: string): string {
  const d = keyToDate(key);
  const dow = (d.getDay() + 6) % 7; // lunes = 0
  d.setDate(d.getDate() - dow);
  return dateToKey(d);
}

export function addMonths(key: string, n: number): string {
  const d = keyToDate(key);
  d.setDate(1);
  d.setMonth(d.getMonth() + n);
  return dateToKey(d);
}

export type CalendarView = 'mes' | 'semana' | 'lista';

/** Días visibles de la vista (mes: semanas completas lunes a domingo). */
export function visibleDays(view: CalendarView, anchor: string): string[] {
  if (view === 'semana') {
    const s = startOfWeek(anchor);
    return Array.from({ length: 7 }, (_, i) => addDays(s, i));
  }
  const first = keyToDate(anchor);
  first.setDate(1);
  const start = startOfWeek(dateToKey(first));
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0, 12);
  const end = addDays(startOfWeek(dateToKey(last)), 6);
  const out: string[] = [];
  for (let k = start; k <= end; k = addDays(k, 1)) out.push(k);
  return out;
}

export function rangeLabel(view: CalendarView, anchor: string): string {
  const d = keyToDate(anchor);
  if (view === 'semana') {
    const s = keyToDate(startOfWeek(anchor));
    const e = keyToDate(addDays(startOfWeek(anchor), 6));
    const f = new Intl.DateTimeFormat('es-CO', { day: 'numeric', month: 'long' });
    return `${f.format(s)} al ${f.format(e)}`;
  }
  return new Intl.DateTimeFormat('es-CO', { month: 'long', year: 'numeric' }).format(d);
}

export function longDay(key: string): string {
  return new Intl.DateTimeFormat('es-CO', { weekday: 'long', day: 'numeric', month: 'long' }).format(keyToDate(key));
}

export function timeOnly(iso?: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat('es-CO', { timeZone: TZ, hour: 'numeric', minute: '2-digit' }).format(d);
}
