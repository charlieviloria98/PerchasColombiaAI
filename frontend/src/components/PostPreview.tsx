import { useId, useState } from 'react';
import { NETWORKS, NETWORK_LABELS } from '../api/types';
import type { NetworkId } from '../api/types';
import { cn } from '../lib/format';
import { SimulatorBadge } from './ui/SimulatorBadge';

const RATIO: Record<NetworkId, { cls: string; text: string }> = {
  instagram: { cls: 'aspect-[4/5]', text: '4:5' },
  facebook: { cls: 'aspect-[1.91/1]', text: '1,91:1' },
  tiktok: { cls: 'aspect-[9/16]', text: '9:16' },
  whatsapp: { cls: 'aspect-[9/16]', text: '9:16' },
};

/**
 * Vista previa neutral por red (no copia las interfaces oficiales): marco con la proporción
 * de la red, el texto tal cual y, en simulación, un sello con texto.
 * Uso: <PostPreview text={texto} simulated />
 * Con ``imageUrl`` (miniatura del mismo origen) la imagen llena el marco, recortada a la
 * proporción de la red, y el texto pasa debajo. Sin ``imageUrl`` se ve igual que antes.
 */
export function PostPreview({
  text,
  simulated,
  imageUrl,
  imageAlt,
}: {
  text: string;
  simulated: boolean;
  imageUrl?: string | null;
  imageAlt?: string;
}) {
  const [net, setNet] = useState<NetworkId>('instagram');
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const base = useId();
  const showImage = Boolean(imageUrl) && failedUrl !== imageUrl;
  const ratio = RATIO[net];
  return (
    <div>
      <div role="tablist" aria-label="Vista previa por red" className="mb-4 flex flex-wrap gap-1 rounded-lg bg-surface-3 p-1">
        {NETWORKS.map((n) => (
          <button
            key={n}
            role="tab"
            id={`${base}-tab-${n}`}
            aria-selected={net === n}
            aria-controls={`${base}-panel`}
            tabIndex={net === n ? 0 : -1}
            onClick={() => setNet(n)}
            onKeyDown={(e) => {
              const i = NETWORKS.indexOf(net);
              if (e.key === 'ArrowRight') setNet(NETWORKS[(i + 1) % NETWORKS.length] as NetworkId);
              if (e.key === 'ArrowLeft') setNet(NETWORKS[(i + NETWORKS.length - 1) % NETWORKS.length] as NetworkId);
            }}
            className={cn(
              'min-h-touch flex-1 whitespace-nowrap rounded-md px-3 text-small font-semibold transition-[background-color,color,box-shadow] duration-fast',
              net === n ? 'bg-surface text-brand-fg shadow-soft' : 'text-ink-2 hover:text-ink',
            )}
          >
            {NETWORK_LABELS[n]}
          </button>
        ))}
      </div>
      <div id={`${base}-panel`} role="tabpanel" aria-labelledby={`${base}-tab-${net}`}>
        <div
          className={cn(
            'relative mx-auto flex w-full max-w-[260px] items-end overflow-hidden rounded-lg border border-dashed border-line-strong bg-surface-3 p-3',
            ratio.cls,
          )}
        >
          {showImage ? (
            <img
              src={imageUrl ?? undefined}
              alt={imageAlt ?? 'Imagen elegida para la publicación'}
              onError={() => setFailedUrl(imageUrl ?? null)}
              className="absolute inset-0 h-full w-full object-cover"
            />
          ) : (
            <p className="relative z-10 line-clamp-6 whitespace-pre-wrap break-words text-small text-ink">
              {imageUrl
                ? 'No se pudo cargar la vista previa de este archivo. Se publicará igual.'
                : text || 'El texto de la publicación aparecerá aquí.'}
            </p>
          )}
          {simulated ? (
            <span className="absolute inset-x-0 top-1/3 z-0 -rotate-12 bg-sim-bg py-1 text-center text-chip font-bold uppercase tracking-[0.06em] text-sim-fg opacity-80">
              SIMULADOR: no se publica de verdad
            </span>
          ) : null}
        </div>
        {imageUrl ? (
          <p className="mx-auto mt-3 line-clamp-6 max-w-[260px] whitespace-pre-wrap break-words text-small text-ink">
            {text || 'El texto de la publicación aparecerá aquí.'}
          </p>
        ) : null}
        <p className="mt-2 text-center text-small text-ink-2">
          Proporción en {NETWORK_LABELS[net]}: {ratio.text}
        </p>
        {simulated ? (
          <p className="mt-2 flex justify-center">
            <SimulatorBadge />
          </p>
        ) : null}
      </div>
    </div>
  );
}
