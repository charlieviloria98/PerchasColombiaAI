import { useId, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { CircleCheck, ClipboardCheck, ImageOff, Music, Pencil, X } from 'lucide-react';
import { ApiError, userMessage } from '../../api/client';
import { useApprove, useApproveBatch, useEditApprovalText, useReject } from '../../api/approvals';
import { NETWORK_LABELS } from '../../api/types';
import type { ApprovalItem } from '../../api/types';
import { cn, formatDateTime, shortText } from '../../lib/format';
import { Button } from '../ui/Button';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { FormField } from '../ui/FormField';
import { SimulatorBadge } from '../ui/SimulatorBadge';
import { StatusChip } from '../ui/StatusChip';
import { useToast } from '../ui/Toast';
import { NetworkBadge, NetworkDot } from '../ui/NetworkBadge';
import { MusicDialog } from './MusicDialog';

const MAX_TEXT = 5000;

/** Nombre de la red con el matiz de "asistida" donde aplica (WhatsApp y TikTok no publican solos). */
export function networkName(item: Pick<ApprovalItem, 'red' | 'asistida'>): string {
  if (item.red === 'tiktok') return 'TikTok asistido';
  return NETWORK_LABELS[item.red];
}

function Preview({ item }: { item: ApprovalItem }) {
  const [failed, setFailed] = useState(false);
  const src = item.archivo_url ?? item.miniatura_url ?? null;
  const adapted = Boolean(item.archivo_url);
  const name = item.nombre_archivo ?? 'archivo';
  const label = `Vista previa de ${name} para ${networkName(item)}`;

  let media;
  if (!src || failed) {
    media = (
      <div className="flex aspect-[4/5] w-full flex-col items-center justify-center gap-2 bg-surface-3 p-4 text-center text-small text-ink-2">
        <ImageOff size={32} aria-hidden="true" />
        <p>{failed ? 'No se pudo cargar la vista previa.' : 'Esta publicación todavía no tiene vista previa del archivo.'}</p>
      </div>
    );
  } else if (item.tipo_archivo === 'video' && adapted) {
    media = (
      <video
        key={item.huella}
        src={src}
        controls
        preload="metadata"
        aria-label={label}
        onError={() => setFailed(true)}
        className="max-h-80 w-full bg-black object-contain"
      />
    );
  } else {
    media = <img src={src} alt={label} onError={() => setFailed(true)} className="max-h-80 w-full object-contain" />;
  }

  return (
    <figure className="mx-auto w-full max-w-[16rem] rounded-[22px] border border-line-strong bg-surface-2 p-2 shadow-card md:max-w-none">
      <div aria-hidden="true" className="mx-auto mb-2 h-1.5 w-12 rounded-full bg-surface-3" />
      <div className="overflow-hidden rounded-[14px] border border-line bg-bg">
        <div className="flex items-center gap-2 border-b border-line px-3 py-2">
          <NetworkBadge red={item.red} size={16} />
          <span className="truncate text-small font-semibold text-ink">{networkName(item)}</span>
        </div>
        {media}
      </div>
      <figcaption className="px-2 pb-1 pt-2.5 text-small text-ink-2">
        {adapted
          ? `Archivo ya preparado para ${networkName(item)}.`
          : 'Miniatura del archivo original en Drive: la copia preparada para la red aún no está disponible.'}
      </figcaption>
    </figure>
  );
}

function NetworkPanel({
  item,
  siblings,
  busy,
  onBusy,
}: {
  item: ApprovalItem;
  /** Las demás redes de la misma publicación. */
  siblings: ApprovalItem[];
  busy: boolean;
  onBusy: (v: boolean) => void;
}) {
  const toast = useToast();
  const approve = useApprove();
  const reject = useReject();
  const edit = useEditApprovalText();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(item.texto ?? '');
  const [fieldError, setFieldError] = useState<string | undefined>();
  const [rejectOpen, setRejectOpen] = useState(false);
  const [musicOpen, setMusicOpen] = useState(false);
  const [reason, setReason] = useState('');
  const reasonId = useId();
  const draftRef = useRef<HTMLTextAreaElement>(null);
  const name = networkName(item);

  const startEdit = () => {
    setDraft(item.texto ?? '');
    setFieldError(undefined);
    setEditing(true);
  };

  const saveText = () => {
    const clean = draft.trim();
    if (!clean) {
      setFieldError('Escriba el texto de la publicación.');
      return;
    }
    if (clean.length > MAX_TEXT) {
      setFieldError(`El texto es demasiado largo: máximo ${MAX_TEXT} caracteres.`);
      return;
    }
    setFieldError(undefined);
    edit.mutate(
      { id: item.id, texto: clean },
      {
        onSuccess: (res) => {
          setEditing(false);
          toast.push({ tone: 'exito', title: `Texto guardado para ${name}`, message: res.mensaje });
        },
        onError: (err) => {
          // 422: el validador explica por qué lo rechazó; el texto NO se guardó y sigue editable.
          setFieldError(userMessage(err));
          draftRef.current?.focus();
        },
      },
    );
  };

  const doApprove = () => {
    onBusy(true);
    approve.mutate(
      { id: item.id, huella: item.huella },
      {
        onSuccess: (res) => {
          toast.push({ tone: 'exito', title: `Aprobada para ${name}`, message: 'Saldrá a la hora programada.' });
          if (res.paquete) {
            toast.push({
              tone: res.paquete.entregado ? 'exito' : 'aviso',
              title: res.paquete.entregado ? `Paquete listo en «${res.paquete.carpeta}»` : 'El paquete no quedó en Drive',
              message: res.paquete.detalle,
            });
          }
        },
        onError: (err) =>
          toast.push({
            tone: 'error',
            title: 'No se aprobó',
            message:
              err instanceof ApiError && err.code === 'contenido_cambio'
                ? 'El contenido cambió mientras lo revisaba. La pantalla se actualizó: revíselo de nuevo y apruébelo.'
                : userMessage(err),
          }),
        onSettled: () => onBusy(false),
      },
    );
  };

  const doReject = () => {
    reject.mutate(
      { id: item.id, motivo: reason },
      {
        onSuccess: () => {
          setRejectOpen(false);
          setReason('');
          toast.push({ tone: 'info', title: `Rechazada para ${name}`, message: 'No se publicará.' });
        },
        onError: (err) => {
          setRejectOpen(false);
          toast.push({ tone: 'error', title: 'No se pudo rechazar', message: userMessage(err) });
        },
      },
    );
  };

  const disabled = busy || editing;

  return (
    <div>
    <div className="grid gap-6 p-4 sm:p-5 md:grid-cols-[minmax(0,17rem)_1fr] lg:p-6">
      <Preview item={item} />

      <div className="min-w-0 space-y-5">
        {item.motivo_pendiente ? (
          <p role="status" className="rounded-md border border-sem-aviso-fg bg-sem-aviso-bg px-3 py-2 text-small font-semibold text-sem-aviso-fg">
            Necesita su aprobación de nuevo: {item.motivo_pendiente}
          </p>
        ) : null}

        {editing ? (
          <div className="space-y-3">
            <FormField
              label={`Texto para ${name}`}
              hint={`${draft.length} caracteres. El texto se revisa antes de guardarse: sin precios, descuentos ni promesas que no estén autorizados.`}
              error={fieldError ? <ReasonList text={fieldError} /> : undefined}
            >
              {(p) => (
                <textarea
                  {...p}
                  ref={draftRef}
                  rows={6}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  className="field-control py-2 aria-[invalid=true]:border-2 aria-[invalid=true]:border-sem-error-fg"
                />
              )}
            </FormField>
            <div className="flex flex-wrap gap-2">
              <Button onClick={saveText} loading={edit.isPending} loadingLabel="Revisando y guardando...">
                Guardar texto
              </Button>
              <Button variant="secondary" onClick={() => setEditing(false)} disabled={edit.isPending}>
                Cancelar
              </Button>
            </div>
          </div>
        ) : (
          <div>
            <p className="eyebrow">Texto que se publicaría</p>
            <p className="mt-2 max-w-prose whitespace-pre-wrap break-words text-base leading-relaxed text-ink">{item.texto || 'Sin texto.'}</p>
            {item.hashtags.length > 0 ? <p className="mt-2 break-words text-small font-medium text-brand-fg">{item.hashtags.join(' ')}</p> : null}
            <Button variant="tertiary" className="-ml-2 mt-2 px-2" icon={<Pencil size={16} aria-hidden="true" />} onClick={startEdit} disabled={busy}>
              Editar texto
            </Button>
          </div>
        )}

        {item.musica_disponible || item.musica ? (
          <div className="rounded-md border border-line bg-surface-2 px-3 py-2">
            <p className="flex items-center gap-2 text-small font-semibold text-ink-2">
              <Music size={16} aria-hidden="true" />
              Música de fondo
            </p>
            <p className="mt-0.5 break-words text-base text-ink">
              {item.musica
                ? `«${item.musica.nombre}» al ${item.musica.volumen} %${item.musica.conservar_audio ? ', con el sonido original debajo' : ', sin el sonido original'}.`
                : 'Sin música: el video suena como se grabó.'}
            </p>
            {item.musica_disponible ? (
              <Button variant="tertiary" className="-ml-2 mt-2 px-2" onClick={() => setMusicOpen(true)} disabled={disabled}>
                {item.musica ? 'Cambiar o quitar la música' : 'Elegir música de fondo'}
              </Button>
            ) : null}
          </div>
        ) : null}

        <dl className="grid gap-x-6 gap-y-1.5 border-t border-line pt-4 text-small sm:grid-cols-[auto_1fr]">
          <dt className="font-semibold text-ink-2">Hora programada</dt>
          <dd className="num font-medium text-ink">{formatDateTime(item.programada_para)}</dd>
          {item.campana ? (
            <>
              <dt className="font-semibold text-ink-2">Campaña</dt>
              <dd className="text-ink">{item.campana}</dd>
            </>
          ) : null}
          {item.promocion ? (
            <>
              <dt className="font-semibold text-ink-2">Promoción</dt>
              <dd className="text-ink">{item.promocion}</dd>
            </>
          ) : null}
        </dl>

        {item.motivo_eleccion ? (
          <details className="text-small text-ink-2">
            <summary className="cursor-pointer rounded-sm py-1 font-semibold text-brand-fg hover:underline">Por qué se eligió este contenido</summary>
            <p className="mt-1 max-w-prose">{item.motivo_eleccion}</p>
          </details>
        ) : null}

        {item.asistida ? (
          <p className="rounded-md bg-sem-info-bg px-3 py-2 text-small text-sem-info-fg">
            {name} es una red asistida: al aprobar, el archivo y el texto quedan listos en la carpeta «{item.carpeta_asistida}» de Drive y usted
            publica desde el celular.
          </p>
        ) : null}

      </div>
    </div>

      <div className="flex flex-col-reverse gap-3 border-t border-line bg-surface-2 px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5 lg:px-6">
        <p className="text-small text-ink-2">
          {editing ? 'Guarde o cancele la edición para poder aprobar.' : item.asistida ? `Al aprobar, queda listo en Drive para publicarlo usted en ${name}.` : `Sale en ${name} a la hora programada solo si la aprueba.`}
        </p>
        <div className="flex flex-wrap gap-2 max-sm:[&>button]:flex-1">
          <Button
            variant="primary"
            icon={<CircleCheck size={16} aria-hidden="true" />}
            onClick={doApprove}
            disabled={disabled}
            loading={approve.isPending}
            loadingLabel="Aprobando..."
          >
            Aprobar
          </Button>
          <Button variant="secondary" icon={<X size={16} aria-hidden="true" />} onClick={() => setRejectOpen(true)} disabled={disabled}>
            Rechazar
          </Button>
        </div>
      </div>

      {musicOpen ? (
        <MusicDialog
          item={item}
          others={siblings.filter((x) => x.id !== item.id && x.musica_disponible)}
          networkName={networkName}
          onClose={() => setMusicOpen(false)}
        />
      ) : null}

      <ConfirmDialog
        open={rejectOpen}
        title={`¿Rechazar la publicación en ${name}?`}
        description={
          <div className="space-y-3">
            <p>No se publicará en esta red. Puede explicar el motivo si quiere; es opcional.</p>
            <div>
              <label htmlFor={reasonId} className="mb-1 block text-small font-semibold text-ink">
                Motivo (opcional)
              </label>
              <textarea
                id={reasonId}
                rows={3}
                maxLength={300}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                className="field-control py-2"
              />
            </div>
          </div>
        }
        keeps="Su archivo original en Drive no se toca."
        confirmLabel="Rechazar"
        busy={reject.isPending}
        onConfirm={doReject}
        onCancel={() => setRejectOpen(false)}
      />
    </div>
  );
}

/**
 * Tarjeta de UNA publicación (un archivo + una hora) con una pestaña por red. Cada red se aprueba por
 * separado, con la huella de lo que se ve en pantalla; "Aprobar todas" usa el lote y envía la huella de cada una.
 */
/** Las razones del validador llegan juntas en un texto: se muestran como lista legible. */
function ReasonList({ text }: { text: string }) {
  const parts = text.split(/(?<=[.!?])\s+/).map((x) => x.trim()).filter(Boolean);
  if (parts.length < 2) return <>{text}</>;
  const [intro, ...rest] = parts;
  return (
    <>
      {intro}
      <ul className="mt-1 list-disc space-y-0.5 pl-5">
        {rest.map((r, i) => (
          <li key={i}>{r}</li>
        ))}
      </ul>
    </>
  );
}

export function ApprovalCard({ items }: { items: ApprovalItem[] }) {
  const toast = useToast();
  const batch = useApproveBatch();
  const base = useId();
  const [activeId, setActiveId] = useState(items[0]?.id ?? '');
  const [busy, setBusy] = useState(false);
  const first = items[0];
  if (!first) return null;
  const active = items.find((i) => i.id === activeId) ?? first;

  const move = (e: KeyboardEvent<HTMLButtonElement>) => {
    const i = items.findIndex((x) => x.id === active.id);
    let next = i;
    if (e.key === 'ArrowRight') next = (i + 1) % items.length;
    else if (e.key === 'ArrowLeft') next = (i + items.length - 1) % items.length;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = items.length - 1;
    else return;
    e.preventDefault();
    const target = items[next];
    if (target) {
      setActiveId(target.id);
      document.getElementById(`${base}-tab-${target.id}`)?.focus();
    }
  };

  const approveAll = () => {
    setBusy(true);
    batch.mutate(
      items.map((i) => ({ id: i.id, huella: i.huella })),
      {
        onSuccess: (res) => {
          const failed = res.resultados.filter((r) => !r.aprobada);
          if (failed.length === 0) {
            toast.push({ tone: 'exito', title: `Aprobó ${res.aprobadas} redes`, message: 'Saldrán a la hora programada.' });
          } else {
            toast.push({
              tone: 'aviso',
              title: `Aprobó ${res.aprobadas} de ${res.resultados.length} redes`,
              message: failed.map((f) => f.error).filter(Boolean).join(' '),
            });
          }
        },
        onError: (err) => toast.push({ tone: 'error', title: 'No se aprobó', message: userMessage(err) }),
        onSettled: () => setBusy(false),
      },
    );
  };

  const title = first.titulo?.trim() || (first.texto ? shortText(first.texto, 60) : '') || 'Publicación sin título';

  return (
    <article aria-labelledby={`${base}-title`} className="overflow-hidden rounded-lg border border-line bg-surface shadow-card">
      <header className="flex flex-wrap items-start justify-between gap-3 px-4 pt-4 sm:px-5 sm:pt-5 lg:px-6">
        <div className="min-w-0">
          <p className="num flex flex-wrap items-center gap-x-2 text-small text-ink-2">
            <span className="font-semibold text-ink">{formatDateTime(first.programada_para)}</span>
            {first.campana ? <span>· {first.campana}</span> : null}
          </p>
          <h2 id={`${base}-title`} className="mt-1 break-words text-h2 font-semibold text-ink">
            {title}
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {first.simulado ? <SimulatorBadge /> : null}
          <StatusChip status="pendiente_aprobacion" />
          {items.length > 1 ? (
            <Button
              variant="secondary"
              icon={<ClipboardCheck size={16} aria-hidden="true" />}
              onClick={approveAll}
              disabled={busy}
              loading={batch.isPending}
              loadingLabel="Aprobando..."
            >
              Aprobar las {items.length} redes
            </Button>
          ) : null}
        </div>
      </header>

      <div role="tablist" aria-label={`Redes de ${title}`} className="mt-4 flex gap-1 overflow-x-auto border-b border-line px-2 sm:px-3 lg:px-4">
        {items.map((i) => (
          <button
            key={i.id}
            type="button"
            role="tab"
            id={`${base}-tab-${i.id}`}
            aria-selected={active.id === i.id}
            aria-controls={`${base}-panel-${i.id}`}
            tabIndex={active.id === i.id ? 0 : -1}
            onClick={() => setActiveId(i.id)}
            onKeyDown={move}
            className={cn(
              '-mb-px inline-flex min-h-touch items-center gap-2 whitespace-nowrap border-b-2 px-3 text-small font-semibold transition-[border-color,color] duration-fast',
              active.id === i.id ? 'border-brand text-ink' : 'border-transparent text-ink-2 hover:border-line-strong hover:text-ink',
            )}
          >
            <NetworkDot red={i.red} />
            {networkName(i)}
          </button>
        ))}
      </div>

      {items.map((i) => (
        <div
          key={i.id}
          role="tabpanel"
          id={`${base}-panel-${i.id}`}
          aria-labelledby={`${base}-tab-${i.id}`}
          hidden={active.id !== i.id}
        >
          <NetworkPanel item={i} siblings={items} busy={busy} onBusy={setBusy} />
        </div>
      ))}
    </article>
  );
}
