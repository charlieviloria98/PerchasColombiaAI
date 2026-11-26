import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { NETWORK_LABELS, NETWORKS } from '../../api/types';
import type { NetworkId } from '../../api/types';

const AXIS = { stroke: 'var(--color-text-2)', fontSize: 13 } as const;

/** Barras de publicaciones por día. Sin animación (DISENO.md 9). */
export function WeeklyBars({ data }: { data: { dia: string; publicadas: number }[] }) {
  return (
    <div role="img" aria-label="Gráfica de publicaciones por día. Los mismos datos están disponibles en la tabla." className="h-64 w-full">
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
          <CartesianGrid stroke="var(--color-border)" strokeDasharray="4 3" vertical={false} />
          <XAxis dataKey="dia" tick={AXIS} />
          <YAxis allowDecimals={false} tick={AXIS} />
          <Tooltip />
          <Bar dataKey="publicadas" name="Publicadas" fill="var(--color-primary)" radius={[4, 4, 0, 0]} isAnimationActive={false} />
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
    <div role="img" aria-label="Gráfica de alcance por red. Los mismos datos están disponibles en la tabla." className="h-72 w-full">
      <ResponsiveContainer>
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: -8 }}>
          <CartesianGrid stroke="var(--color-border)" strokeDasharray="4 3" vertical={false} />
          <XAxis dataKey="dia" tick={AXIS} />
          <YAxis tick={AXIS} />
          <Tooltip />
          <Legend />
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
  );
}
