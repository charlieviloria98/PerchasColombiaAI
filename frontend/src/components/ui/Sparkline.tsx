import { useId } from 'react';
import { cn } from '../../lib/format';

export interface SparklineProps {
  /** Serie en orden cronológico (la última cifra es la más reciente). */
  values: number[];
  /** Prefijo del nombre accesible: «Últimos 7 días» → «Últimos 7 días: 3, 5, 4…». */
  label: string;
  /** Color de la línea (token CSS). Por omisión, la marca; si la métrica es de una red, su color. */
  color?: string;
  width?: number;
  height?: number;
  className?: string;
}

/**
 * Minigráfico propio en SVG (docs/DISENO-REDXORIA.md 6.4): línea de 1.5 px con área al 12 % y
 * punto final. Sin ejes ni etiquetas; no carga Recharts. Con menos de dos puntos no se dibuja.
 */
export function Sparkline({ values, label, color = 'var(--color-brand)', width = 96, height = 32, className }: SparklineProps) {
  const gradId = useId();
  const clean = values.filter((v) => Number.isFinite(v));
  if (clean.length < 2) return null;

  const pad = 3;
  const max = Math.max(...clean);
  const min = Math.min(...clean);
  const span = max - min || 1;
  const stepX = (width - pad * 2) / (clean.length - 1);
  const pts = clean.map((v, i) => {
    const x = pad + i * stepX;
    // Serie plana: línea a media altura (no pegada al borde).
    const y = max === min ? height / 2 : pad + (1 - (v - min) / span) * (height - pad * 2);
    return [Number(x.toFixed(2)), Number(y.toFixed(2))] as const;
  });
  const line = pts.map(([x, y]) => `${x},${y}`).join(' ');
  const first = pts[0] as readonly [number, number];
  const last = pts[pts.length - 1] as readonly [number, number];
  const area = `${first[0]},${height} ${line} ${last[0]},${height}`;

  return (
    <svg
      role="img"
      aria-label={`${label}: ${clean.join(', ')}`}
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className={cn('shrink-0 overflow-visible', className)}
    >
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.22" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon points={area} fill={`url(#${gradId})`} />
      <polyline points={line} fill="none" stroke={color} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={last[0]} cy={last[1]} r="2.75" fill={color} />
      <circle cx={last[0]} cy={last[1]} r="5.5" fill={color} opacity="0.18" />
    </svg>
  );
}
