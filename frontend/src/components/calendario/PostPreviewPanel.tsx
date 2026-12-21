import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ImageOff } from 'lucide-react';
import { NETWORK_LABELS } from '../../api/types';
import type { NetworkId, Post } from '../../api/types';
import { formatDateTime } from '../../lib/format';
import { postTitle } from '../PostParts';
import { NetworkBadge } from '../ui/NetworkBadge';
import { SidePanel } from '../ui/SidePanel';
import { SimulatorBadge } from '../ui/SimulatorBadge';
import { StatusChip } from '../ui/StatusChip';

const RATIO: Record<NetworkId, string> = {
  instagram: 'aspect-[4/5]',
  facebook: 'aspect-[1.91/1]',
  tiktok: 'aspect-[9/16] max-h-[22rem]',
  whatsapp: 'aspect-[9/16] max-h-[22rem]',
};

/**
 * Vista previa de una publicación del calendario (docs/DISENO-REDXORIA.md 6.11): panel lateral con
 * un marco de teléfono neutro (no copia la interfaz de la red), estado, red y hora.
 * Solo lee: para cambiar algo se va a la pantalla que ya lo hace (Por aprobar o Historial).
 */
export function PostPreviewPanel({ post, onClose }: { post: Post | null; onClose: () => void }) {
  return (
    <SidePanel
      open={post !== null}
      eyebrow="Vista previa"
      title={post ? postTitle(post) : ''}
      onClose={onClose}
      initialFocus="[data-panel-body] a, [data-panel-body] button"
      footer={
        post ? (
          post.estado === 'pendiente_aprobacion' ? (
            <Link to="/aprobaciones" className="btn-link-primary">
              Revisar en Por aprobar
            </Link>
          ) : (
            <Link to="/historial" className="btn-link-secondary">
              Ver en Historial
            </Link>
          )
        ) : null
      }
    >
      {post ? <PreviewBody post={post} /> : null}
    </SidePanel>
  );
}

function PreviewBody({ post }: { post: Post }) {
  const [failed, setFailed] = useState(false);
  const when = post.programada_para ?? post.publicada_en;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <StatusChip status={post.estado} externalId={post.external_id} />
        {post.simulado ? <SimulatorBadge /> : null}
      </div>

      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-base">
        <dt className="text-small font-semibold text-ink-2">Red</dt>
        <dd className="flex items-center gap-2 text-ink">
          <NetworkBadge red={post.red} />
          {NETWORK_LABELS[post.red]}
        </dd>
        <dt className="text-small font-semibold text-ink-2">{post.publicada_en && !post.programada_para ? 'Publicada' : 'Hora'}</dt>
        <dd className="num text-ink">{formatDateTime(when)}</dd>
        {post.campana ? (
          <>
            <dt className="text-small font-semibold text-ink-2">Campaña</dt>
            <dd className="text-ink">{post.campana}</dd>
          </>
        ) : null}
      </dl>

      {/* Marco de teléfono neutro: borde de 1 px y radio 24. */}
      <figure className="mx-auto w-full max-w-[18rem] rounded-[24px] border border-line-strong bg-surface-2 p-2.5 shadow-card">
        <div className="mx-auto mb-2 h-1.5 w-14 rounded-full bg-surface-3" aria-hidden="true" />
        <div className="overflow-hidden rounded-[16px] border border-line bg-bg">
          <div className="flex items-center gap-2 border-b border-line px-3 py-2">
            <NetworkBadge red={post.red} size={16} />
            <span className="truncate text-small font-semibold text-ink">{NETWORK_LABELS[post.red]}</span>
          </div>
          {post.miniatura_url && !failed ? (
            <img
              src={post.miniatura_url}
              alt={`Imagen de la publicación en ${NETWORK_LABELS[post.red]}`}
              onError={() => setFailed(true)}
              className={`${RATIO[post.red]} w-full object-cover`}
            />
          ) : (
            <div className={`${RATIO[post.red]} flex w-full flex-col items-center justify-center gap-2 bg-surface-3 p-4 text-center text-small text-ink-2`}>
              <ImageOff size={28} aria-hidden="true" />
              {failed ? 'No se pudo cargar la imagen.' : 'Sin imagen de vista previa.'}
            </div>
          )}
          <figcaption className="max-h-48 overflow-y-auto whitespace-pre-wrap break-words px-3 py-3 text-small text-ink">
            {post.texto?.trim() || 'Sin texto.'}
          </figcaption>
        </div>
      </figure>

      {post.motivo ? <p className="note text-small">{post.motivo}</p> : null}
    </div>
  );
}
