import { useState } from 'react';
import { PauseCircle, PlayCircle } from 'lucide-react';
import { userMessage } from '../../api/client';
import { useAutomation, useAutomationToggle } from '../../api/hooks';
import { formatDateTime } from '../../lib/format';
import { Button } from '../ui/Button';
import { cn } from '../../lib/format';
import { useCodeGate } from '../ui/CodeGate';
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
  const gate = useCodeGate();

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
    const done = (next: { proxima_publicacion?: string | null }) => {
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
    };
    const fail = (err: unknown) => {
      setConfirm(null);
      toast.push({ tone: 'error', title: 'No se pudo cambiar el estado', message: userMessage(err) });
    };
    if (action === 'resume') {
      // Con el servicio de códigos instalado, reanudar pide código (F7-04).
      let result: { proxima_publicacion?: string | null } = {};
      void gate.attempt('reanudar_automatizacion', async (codigo) => { result = await toggle.mutateAsync({ action, codigo }); }, {
        onSuccess: () => done(result),
        onError: fail,
        confirmLabel: 'Reanudar',
        description: 'Reanudar la automatización puede publicar en sus redes. Confirme con el código.',
      }).then(() => setConfirm(null));
      return;
    }
    toggle.mutate(action, { onSuccess: done, onError: fail });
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
          className={cn(
            'inline-flex min-h-touch items-center gap-2 rounded-full border px-3 text-small font-semibold transition-colors duration-fast ease-out sm:pl-3 sm:pr-4',
            !known
              ? 'border-line bg-surface-2 text-ink-muted'
              : active
                ? 'border-[color-mix(in_srgb,var(--sem-exito-fg)_25%,transparent)] bg-sem-exito-bg text-sem-exito-fg hover:brightness-[0.97]'
                : 'border-[color-mix(in_srgb,var(--sem-aviso-fg)_25%,transparent)] bg-sem-aviso-bg text-sem-aviso-fg hover:brightness-[0.97]',
            'disabled:cursor-not-allowed',
          )}
        >
          <span aria-hidden="true" className="relative hidden h-2 w-2 sm:inline-flex">
            <span className="relative h-2 w-2 rounded-full bg-current" />
          </span>
          <Icon size={18} aria-hidden="true" className="sm:hidden" />
          <span className="hidden sm:inline">Automatización: {label}</span>
        </button>
      )}

      {gate.dialog}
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
