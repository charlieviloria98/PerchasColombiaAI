import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, userMessage } from '../../api/client';
import { useResource } from '../../api/hooks';
import { PROPOSALS_PATH } from '../../api/calendarProposals';
import type { CampaignProposal, ProposalPage } from '../../api/calendarProposals';
import { NETWORK_LABELS } from '../../api/types';
import type { NetworkId } from '../../api/types';
import { longDay } from '../../lib/dates';
import { Button } from '../ui/Button';
import { Card, ResourceView } from '../ui/PageParts';
import { useToast } from '../ui/Toast';

const DEFAULT_NETWORKS: NetworkId[] = ['facebook', 'instagram'];

/**
 * Propuestas de campaña por fecha comercial. "Crear borrador" crea una campaña en borrador SIN
 * promociones ni descuentos: las condiciones las agrega usted después.
 */
export function ProposalsSection() {
  const q = useResource<ProposalPage>('calendar-proposals', PROPOSALS_PATH);
  const qc = useQueryClient();
  const toast = useToast();
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [created, setCreated] = useState<string[]>([]);

  const create = async (p: CampaignProposal) => {
    setBusyKey(p.clave);
    try {
      await api.post('/api/campaigns', {
        nombre: p.nombre,
        inicia: p.publicar_desde,
        termina: p.fecha,
        redes: DEFAULT_NETWORKS,
        estado: 'borrador',
        descripcion: `Borrador creado desde la fecha comercial «${p.nombre}». Sin descuentos.`,
      });
      setCreated((c) => [...c, p.clave]);
      toast.push({ tone: 'exito', title: 'Borrador creado', message: `«${p.nombre}» quedó en Campañas como borrador, sin descuentos.` });
      void qc.invalidateQueries({ queryKey: ['campaigns'] });
    } catch (e) {
      toast.push({ tone: 'error', title: 'No se pudo crear el borrador', message: userMessage(e) });
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <Card title="Campañas sugeridas por fechas comerciales" className="mt-6">
      <div className="space-y-4">
        <p className="rounded-md bg-sem-info-bg p-3 text-small text-sem-info-fg">
          Son solo sugerencias. «Crear borrador» crea una campaña en borrador para {DEFAULT_NETWORKS.map((n) => NETWORK_LABELS[n]).join(' e ')}, sin descuentos ni
          promociones: usted decide después qué ofrecer y con qué condiciones.
        </p>
        <ResourceView
          query={q}
          endpoint={PROPOSALS_PATH}
          fallback="cards"
          notConnected={{ title: 'Las sugerencias aún no están conectadas', description: 'Falta conectar las propuestas de campaña con el programa.' }}
          empty={{ title: 'No hay fechas comerciales próximas', description: 'Cuando se acerque una, aquí verá una propuesta de campaña.' }}
          isEmpty={(d) => d.items.length === 0}
        >
          {(d) => (
            <ul className="divide-y divide-line" aria-label="Propuestas de campaña">
              {d.items.map((p) => (
                <li key={p.clave} className="flex flex-wrap items-start justify-between gap-3 py-4 first:pt-0 last:pb-0">
                  <div className="min-w-0 space-y-1">
                    <p className="text-base font-semibold text-ink">
                      {p.nombre} <span className="font-normal text-ink-2">· {longDay(p.fecha)}</span>
                    </p>
                    <p className="text-small text-ink-2">
                      Publicar desde {longDay(p.publicar_desde)} ({p.anticipacion_dias} días antes).
                      {p.categorias_sugeridas.length ? ` Categorías sugeridas: ${p.categorias_sugeridas.join(', ')}.` : ''}
                    </p>
                    {!p.verificada ? <p className="text-small font-semibold text-sem-aviso-fg">Fecha sin verificar: confírmela antes de usarla.</p> : null}
                    {p.nota ? <p className="text-small text-ink-2">{p.nota}</p> : null}
                  </div>
                  <Button
                    variant="secondary"
                    onClick={() => void create(p)}
                    disabled={created.includes(p.clave)}
                    loading={busyKey === p.clave}
                    loadingLabel="Creando..."
                  >
                    {created.includes(p.clave) ? 'Borrador creado' : 'Crear borrador'}
                    <span className="sr-only"> de {p.nombre}</span>
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </ResourceView>
      </div>
    </Card>
  );
}
