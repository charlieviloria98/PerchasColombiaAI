import { Info } from 'lucide-react';
import { useResource } from '../api/hooks';
import { FUENTE_ENDPOINT } from '../api/fuentes';
import type { FuentesResumen } from '../api/fuentes';
import { ConexionFuentesCard } from '../components/fuentes/ConexionFuentesCard';
import { FuenteForm } from '../components/fuentes/FuenteForm';
import { FuentesTable } from '../components/fuentes/FuentesTable';
import { PresupuestoCard } from '../components/fuentes/PresupuestoCard';
import { AVISO_FUENTES } from '../legal/avisos';
import { formatDateTime } from '../lib/format';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';

/** Fuentes autorizadas: cuentas de terceros que dieron permiso. Todo lo que se trae pasa por «Por aprobar». */
export default function FuentesAutorizadas() {
  const q = useResource<FuentesResumen>('fuentes', FUENTE_ENDPOINT, undefined, { refetchInterval: 30_000 });
  return (
    <>
      <PageHeader eyebrow="Contenido"
        title="Fuentes autorizadas"
        description="Cuentas de familiares, personas o negocios que le dieron permiso para usar su contenido. Perchas las lee una vez al día."
      />
      <div className="space-y-6">
        <p role="note" className="flex items-start gap-2 rounded-lg border border-line bg-surface-2 p-3 text-base text-ink">
          <Info size={20} aria-hidden="true" className="mt-0.5 shrink-0" />
          <span>{AVISO_FUENTES}</span>
        </p>

        <Card title="Agregar una fuente">
          <FuenteForm />
        </Card>

        <ResourceView
          query={q}
          endpoint={FUENTE_ENDPOINT}
          fallback="cards"
          notConnected={{ title: 'Las fuentes autorizadas aún no están conectadas', description: 'Falta conectar este módulo con el programa.', motif: 'rollo' }}
          empty={{ title: 'Sin datos', description: 'No se pudo leer el estado de las fuentes.' }}
        >
          {(d) => (
            <div className="space-y-6">
              <ConexionFuentesCard conexion={d.conexion} />
              <PresupuestoCard key={`${d.presupuesto.limite_usd}-${d.presupuesto.mes}`} presupuesto={d.presupuesto} />
              <Card title="Fuentes registradas">
                {d.proxima_lectura ? <p className="mb-3 text-small text-ink-2">Próxima lectura: {formatDateTime(d.proxima_lectura)}</p> : null}
                {d.items.length === 0 ? (
                  <p className="text-base text-ink-2">Todavía no hay fuentes. Agregue la primera con el formulario de arriba.</p>
                ) : (
                  <FuentesTable items={d.items} conexion={d.conexion} presupuesto={d.presupuesto} enCurso={d.lectura_en_curso} />
                )}
              </Card>
            </div>
          )}
        </ResourceView>
      </div>
    </>
  );
}
