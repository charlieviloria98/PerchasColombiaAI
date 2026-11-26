import { useAutomation } from '../api/hooks';
import { AutomationToggle } from '../components/layout/AutomationToggle';
import { EmptyState } from '../components/ui/EmptyState';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { KpiCard } from '../components/ui/KpiCard';
import { formatDateTime } from '../lib/format';

const ENDPOINT = '/api/automation';
const MOTOR_TEXT = { funcionando: 'Funcionando', detenido: 'Detenido', error: 'Con error' } as const;

export default function Control() {
  const q = useAutomation();
  return (
    <>
      <PageHeader
        title="Control de automatización"
        description="Pause o reanude todo con un solo botón. Pausar no borra nada: lo programado queda guardado."
      />
      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        fallback="cards"
        notConnected={{
          title: 'El motor aún no está conectado',
          description: 'Falta conectar el motor de automatización con el programa. Cuando esté listo, podrá pausarlo y reanudarlo desde aquí.',
          motif: 'carrete',
        }}
        empty={{ title: 'Sin datos del motor', description: 'El motor todavía no informó su estado.', motif: 'carrete' }}
      >
        {(a) => (
          <div className="space-y-6">
            <Card>
              <p className="mb-4 text-h3 font-semibold text-ink">
                {a.activa
                  ? `Automatización activa.${a.proxima_publicacion ? ` La próxima publicación sale ${formatDateTime(a.proxima_publicacion)}.` : ''}`
                  : 'Automatización en pausa. No se publicará nada hasta que la reanude.'}
              </p>
              <AutomationToggle large />
            </Card>
            <section aria-label="Estado del motor" className="grid gap-4 sm:grid-cols-3">
              <KpiCard label="Motor" value={MOTOR_TEXT[a.motor]} />
              <KpiCard label="Publicaciones en cola" value={a.en_cola} />
              <KpiCard label="Vencidas por decidir" value={a.vencidas} alert={a.vencidas > 0} />
            </section>
            <Card title="Recuperación de publicaciones vencidas">
              {a.vencidas === 0 ? (
                <EmptyState
                  motif="carrete"
                  title="No hay publicaciones vencidas"
                  description="Si el equipo estuvo apagado a la hora de una publicación, aquí podrá decidir qué hacer con cada una. Cada decisión queda registrada."
                />
              ) : (
                <p className="text-base text-ink-2">
                  Hay {a.vencidas} publicaciones que ya pasaron de hora. La lista para decidir qué hacer con cada una se conectará en la
                  siguiente fase.
                </p>
              )}
            </Card>
          </div>
        )}
      </ResourceView>
    </>
  );
}
