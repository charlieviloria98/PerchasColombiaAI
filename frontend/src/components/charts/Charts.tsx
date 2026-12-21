import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { NETWORK_LABELS, NETWORKS } from '../../api/types';
import type { NetworkId } from '../../api/types';

/** Rótulos de los ejes: relleno (no trazo) para que se lean nítidos. */
const AXIS = { fill: 'var(--color-text-2)', fontSize: 13, fontFamily: "'Geist Mono Variable', ui-monospace, monospace" } as const;

/** "2026-12-04" -> "jue 4"; cualquier otro texto se deja igual. */
export function shortDay(value: unknown): string {
  const text = String(value ?? '');
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
  if (!m) return text;
  const date = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const weekday = new Intl.DateTimeFormat('es-CO', { weekday: 'short' }).format(date).replace('.', '');
  return `${weekday} ${date.getDate()}`;
}

const TOOLTIP = {
  contentStyle: {
    background: 'var(--color-surface)',
    border: '1px solid var(--color-border)',
    borderRadius: 8,
    boxShadow: 'var(--shadow-pop)',
    color: 'var(--color-text)',
    fontSize: 14,
    padding: '8px 12px',
  },
  labelStyle: { color: 'var(--color-text-2)', fontWeight: 600, marginBottom: 4 },
  cursor: { fill: 'var(--overlay-hover)' },
  labelFormatter: (label: unknown) => shortDay(label),
} as const;

/** Barras de publicaciones por día. Sin animación (DISENO.md 9). */
export function WeeklyBars({ data }: { data: { dia: string; publicadas: number }[] }) {
  return (
    <div role="img" aria-label="Gráfica de publicaciones por día. Los mismos datos están disponibles en la tabla." className="h-64 w-full">
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
          <CartesianGrid stroke="var(--color-border)" strokeDasharray="2 4" vertical={false} />
          <XAxis dataKey="dia" tick={AXIS} tickFormatter={shortDay} axisLine={{ stroke: 'var(--color-border)' }} tickLine={false} tickMargin={8} />
          <YAxis allowDecimals={false} tick={AXIS} axisLine={false} tickLine={false} />
          <Tooltip {...TOOLTIP} />
          <Bar dataKey="publicadas" name="Publicadas" fill="var(--color-brand)" radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

const COLORS: Record<NetworkId, string> = {
  instagram: 'var(--chart-instagram)',
  facebook: 'var(--chart-facebook)',
  tiktok: 'var(--chart-tiktok)',
  whatsapp: 'var(--chart-whatsapp)',
};

interface DotProps {
  cx?: number;
  cy?: number;
  stroke?: string;
}

/** Marcador de forma distinta por red: círculo, cuadrado, triángulo y rombo. */
function dotFor(net: NetworkId) {
  const Dot = ({ cx = 0, cy = 0, stroke }: DotProps) => {
    const fill = stroke;
    switch (net) {
      case 'instagram':
        return <circle cx={cx} cy={cy} r={5} fill={fill} />;
      case 'facebook':
        return <rect x={cx - 4.5} y={cy - 4.5} width={9} height={9} fill={fill} />;
      case 'tiktok':
        return <polygon points={`${cx},${cy - 6} ${cx + 6},${cy + 5} ${cx - 6},${cy + 5}`} fill={fill} />;
      default:
        return <polygon points={`${cx},${cy - 6} ${cx + 6},${cy} ${cx},${cy + 6} ${cx - 6},${cy}`} fill={fill} />;
    }
  };
  return Dot;
}

/** Líneas por red con marcador de forma y leyenda (no depende solo del color). */
export function NetworkLines({ data }: { data: Record<string, string | number | undefined>[] }) {
  return (
    <div>
    <div role="img" aria-label="Gráfica de alcance por red. Los mismos datos están disponibles en la tabla." className="h-72 w-full">
      <ResponsiveContainer>
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: -8 }}>
          <CartesianGrid stroke="var(--color-border)" strokeDasharray="2 4" vertical={false} />
          <XAxis dataKey="dia" tick={AXIS} tickFormatter={shortDay} axisLine={{ stroke: 'var(--color-border)' }} tickLine={false} tickMargin={8} />
          <YAxis tick={AXIS} axisLine={false} tickLine={false} />
          <Tooltip {...TOOLTIP} cursor={{ stroke: 'var(--color-border-strong)', strokeWidth: 1, strokeDasharray: '3 3' }} />
          {NETWORKS.map((n) => (
            <Line
              key={n}
              type="monotone"
              dataKey={n}
              name={NETWORK_LABELS[n]}
              stroke={COLORS[n]}
              strokeWidth={2}
              dot={dotFor(n)}
              isAnimationActive={false}
              connectNulls
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
      <NetworkLegend />
    </div>
  );
}

/** Leyenda propia (HTML): forma del marcador + color + nombre, nunca solo color. */
export function NetworkLegend() {
  return (
    <ul aria-label="Leyenda" className="mt-3 flex flex-wrap justify-center gap-x-5 gap-y-2 text-small text-ink-2">
      {NETWORKS.map((n) => {
        const Dot = dotFor(n);
        return (
          <li key={n} className="flex items-center gap-2">
            <svg width="22" height="14" viewBox="0 0 22 14" aria-hidden="true">
              <line x1="0" y1="7" x2="22" y2="7" stroke={COLORS[n]} strokeWidth="2" />
              <Dot cx={11} cy={7} stroke={COLORS[n]} />
            </svg>
            {NETWORK_LABELS[n]}
          </li>
        );
      })}
    </ul>
  );
}
