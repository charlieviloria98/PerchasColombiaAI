import { NETWORK_LABELS } from '../api/types';
import type { Post } from '../api/types';
import { formatDateTime, shortText } from '../lib/format';
import { SimulatorBadge } from './ui/SimulatorBadge';
import { StatusChip } from './ui/StatusChip';

export function postTitle(p: Post): string {
  return p.titulo?.trim() || (p.texto ? shortText(p.texto, 80) : '') || 'Publicación sin título';
}

/** Ficha de publicación para móvil y listas: título, estado, red y fecha. */
export function PostCard({ post }: { post: Post }) {
  return (
    <div className="space-y-2">
      <div className="flex items-start justify-between gap-2">
        <p className="min-w-0 break-words text-base font-semibold text-ink">{postTitle(post)}</p>
        <StatusChip status={post.estado} externalId={post.external_id} />
      </div>
      <p className="text-small text-ink-2">
        {NETWORK_LABELS[post.red]} · {formatDateTime(post.programada_para ?? post.publicada_en)}
      </p>
      {post.simulado ? <SimulatorBadge /> : null}
      {post.motivo ? <p className="text-small text-ink-2">{post.motivo}</p> : null}
    </div>
  );
}
