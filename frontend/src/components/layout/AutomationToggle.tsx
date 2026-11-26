import { useState } from 'react';
import { PauseCircle, PlayCircle } from 'lucide-react';
import { userMessage } from '../../api/client';
import { useAutomation, useAutomationToggle } from '../../api/hooks';
import { formatDateTime } from '../../lib/format';
import { Button } from '../ui/Button';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { useToast } from '../ui/Toast';

/**
 * Botón de automatización siempre visible: "Automatización: Activa" con opción de pausar,
 * o "En pausa" con opción de reanudar. Pausar pide confirmación (acción peligrosa).
 * Uso: <AutomationToggle /> (barra superior) o <AutomationToggle large /> (Control de automatización).
 */
export function AutomationToggle({ large = false }: { large?: boolean }) {
  const state = useAutomation();
  const toggle = useAutomationToggle();
  const toast = useToast();
  const [confirm, setConfirm] = useState<'pause' | 'resume' | null>(null);

  const known = state.data !== undefined;
  const active = state.data?.activa === true;
  const label = state.isLoading
    ? 'Verificando'
    : !known
      ? 'Sin datos'
      : active
        ? 'Activa'
        : 'En pausa';

  const run = (action: 'pause' | 'resume') => {
    toggle.mutate(action, {
      onSuccess: (next) => {
        setConfirm(null);
        if (action === 'pause') {
          toast.push({
            tone: 'aviso',
            title: 'Automatización en pausa',
            message: 'No se publicará nada hasta que la reanude.',
          });
        } else {
          toast.push({
            tone: 'exito',
            title: 'Automatización activa',
            message: next.proxima_publicacion
              ? `La próxima publicación sale ${formatDateTime(next.proxima_publicacion)}.`
              : 'No hay publicaciones programadas todavía.',
          });
        }
      },
      onError: (err) => {
        setConfirm(null);
        toast.push({ tone: 'error', title: 'No se pudo cambiar el estado', message: userMessage(err) });
      },
    });
  };

  const Icon = active ? PauseCircle : PlayCircle;
  const actionText = active ? 'Pausar todo' : 'Reanudar';

  return (
    <>
      {large ? (
        <Button
          variant={active ? 'danger' : 'primary'}
          className="min-h-[56px] px-8 text-h3"
          disabled={!known}
          onClick={() => setConfirm(active ? 'pause' : 'resume')}
          icon={<Icon size={24} aria-hidden="true" />}
        >
          {known ? actionText : 'Sin datos del motor'}
        </Button>
      ) : (
        <button
          type="button"
          disabled={!known}
          onClick={() => setConfirm(active ? 'pause' : 'resume')}
          aria-label={known ? `Automatización: ${label}. ${actionText}` : `Automatización: ${label}`}
          className="inline-flex min-h-touch items-center gap-2 rounded-md border-[1.5px] border-line-strong px-3 text-small font-semibold text-ink hover:bg-surface-3 disabled:opacity-60"
        >
          <Icon size={20} aria-hidden="true" />
          <span className="hidden sm:inline">Automatización: {label}</span>
        </button>
      )}

      <ConfirmDialog
        open={confirm === 'pause'}
        tone="danger"
        title="¿Pausar toda la automatización?"
        description="No se publicará nada hasta que la reanude."
        keeps="Lo que ya está publicado no cambia, y lo programado queda guardado. Podrá reanudar cuando quiera."
        confirmLabel="Pausar todo"
        busy={toggle.isPending}
        onConfirm={() => run('pause')}
        onCancel={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm === 'resume'}
        tone="primary"
        title="¿Reanudar la automatización?"
        description="Las publicaciones que ya pasaron de hora no se publicarán de golpe: le mostraremos qué hacer con cada una."
        confirmLabel="Reanudar"
        busy={toggle.isPending}
        onConfirm={() => run('resume')}
        onCancel={() => setConfirm(null)}
      />
    </>
  );
}
