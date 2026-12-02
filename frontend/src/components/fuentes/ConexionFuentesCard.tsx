import { CircleAlert, CircleCheck } from 'lucide-react';
import { CONEXION_TEXTOS } from '../../api/fuentes';
import type { FuentesConexion } from '../../api/fuentes';
import { Card } from '../ui/PageParts';

/** Estado de la conexión de lectura (ScrapeCreators vía Composio + Drive). Texto fijo por estado. */
export function ConexionFuentesCard({ conexion }: { conexion: FuentesConexion }) {
  const ok = conexion.estado === 'OK';
  const Icon = ok ? CircleCheck : CircleAlert;
  const texto = CONEXION_TEXTOS[conexion.estado] ?? conexion.mensaje ?? 'Estado desconocido';
  return (
    <Card title="Conexión de lectura">
      <p
        role="status"
        data-estado={conexion.estado}
        className={ok ? 'flex items-start gap-2 text-base font-semibold text-sem-exito-fg' : 'flex items-start gap-2 text-base font-semibold text-sem-error-fg'}
      >
        <Icon size={20} aria-hidden="true" className="mt-0.5 shrink-0" />
        <span>{texto}</span>
      </p>
      {!ok ? <p className="mt-2 text-small text-ink-2">Mientras no esté lista, Perchas no lee ninguna cuenta.</p> : null}
    </Card>
  );
}
