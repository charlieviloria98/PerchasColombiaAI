import { useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import type { FormEvent } from 'react';
import { createPortal } from 'react-dom';
import { api, userMessage } from '../api/client';
import { useResource } from '../api/hooks';
import type { Page } from '../api/types';
import { useAction } from '../api/panel';
import type { Backup, BackupValidation, RestoreResult } from '../api/panel';
import { Button } from '../components/ui/Button';
import { useCodeGate } from '../components/ui/CodeGate';
import { ConfirmationCodeDialog } from '../components/ui/ConfirmationCodeDialog';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { FormField, SelectInput, TextInput } from '../components/ui/FormField';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { useToast } from '../components/ui/Toast';
import { AVISO_RESPALDOS } from '../legal/avisos';
import { useFocusTrap } from '../lib/hooks';
import { formatBytes, formatDateTime } from '../lib/format';

const ENDPOINT = '/api/backups';
const RESTORE_WORD = 'RESTAURAR';

export const MIN_PASSPHRASE = 12;
const CUSTOM = '__otra__';
const ABSOLUTE_PATH = /^([a-zA-Z]:[\\/]|\\\\)/;

interface Destinations {
  sugeridos: { ruta: string; etiqueta: string }[];
}

function CreateBackup() {
  const [open, setOpen] = useState(false);
  const [pass, setPass] = useState('');
  const [again, setAgain] = useState('');
  const [ack, setAck] = useState(false);
  const [err, setErr] = useState<string>();
  const [dest, setDest] = useState('');
  const [custom, setCustom] = useState('');
  const [destErr, setDestErr] = useState<string>();
  const dests = useResource<Destinations>('backup-destinations', `${ENDPOINT}/destinations`, undefined, { enabled: open });
  const gate = useCodeGate();
  const qc = useQueryClient();
  const toast = useToast();
  const [creating, setCreating] = useState(false);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (pass.length < MIN_PASSPHRASE) {
      return setErr(`Use una frase de paso de al menos ${MIN_PASSPHRASE} caracteres. Una frase corta se adivina con facilidad.`);
    }
    if (pass !== again) return setErr('Las dos frases de paso no coinciden. Escríbalas de nuevo.');
    if (!ack) return setErr('Marque la casilla para confirmar que guardó la frase de paso.');
    const destino = dest === CUSTOM ? custom.trim() : dest;
    if (dest === CUSTOM && !ABSOLUTE_PATH.test(destino)) {
      return setDestErr('Escriba una ruta completa, por ejemplo D:\\Respaldos o \\\\servidor\\carpeta.');
    }
    setErr(undefined);
    setDestErr(undefined);
    setCreating(true);
    // Un destino distinto del predeterminado pide código (428): el diálogo se abre solo.
    void gate
      .attempt('respaldo_destino_externo', (codigo) => api.post(ENDPOINT, { frase_de_paso: pass, ...(destino ? { destino } : {}), ...(codigo ? { codigo } : {}) }), {
        confirmLabel: 'Crear respaldo',
        description: 'Guardar el respaldo fuera de la carpeta de Perchas pide un código de confirmación.',
        onSuccess: () => {
          toast.push({ tone: 'exito', title: 'Respaldo creado', message: 'Quedó cifrado con su frase de paso. Guárdela: sin ella no se puede recuperar.' });
          ['backups', 'settings'].forEach((k) => void qc.invalidateQueries({ queryKey: [k] }));
          setPass('');
          setAgain('');
          setAck(false);
          setOpen(false);
          setDestErr(undefined);
        },
        onError: (error) => setDestErr(userMessage(error)),
      })
      .finally(() => setCreating(false));
  };
  if (!open) return <Button onClick={() => setOpen(true)}>Crear respaldo ahora</Button>;
  return (
    <>
    <form onSubmit={submit} noValidate className="space-y-4" aria-label="Crear respaldo">
      <div className="grid gap-3 md:grid-cols-2">
        <FormField label="Frase de paso" hint={`Mínimo ${MIN_PASSPHRASE} caracteres. Con ella se cifra el respaldo. El programa no la guarda.`}>
          {(p) => <TextInput {...p} type="password" autoComplete="new-password" maxLength={300} value={pass} onChange={(e) => setPass(e.target.value)} />}
        </FormField>
        <FormField label="Repita la frase de paso">
          {(p) => <TextInput {...p} type="password" autoComplete="new-password" maxLength={300} value={again} onChange={(e) => setAgain(e.target.value)} />}
        </FormField>
      </div>
      <FormField label="Dónde guardar el respaldo" error={dest === CUSTOM ? undefined : destErr} hint="Si no elige nada, se guarda en la carpeta de respaldos de Perchas. Guardar en otra carpeta pide un código de confirmación.">
        {(p) => (
          <SelectInput {...p} value={dest} onChange={(e) => { setDest(e.target.value); setDestErr(undefined); }}>
            <option value="">Carpeta de respaldos de Perchas (predeterminada)</option>
            {(dests.data?.sugeridos ?? []).map((d) => (
              <option key={d.ruta} value={d.ruta}>
                {d.etiqueta} ({d.ruta})
              </option>
            ))}
            <option value={CUSTOM}>Otra carpeta (escribir la ruta)</option>
          </SelectInput>
        )}
      </FormField>
      {dest === CUSTOM ? (
        <div className="space-y-3">
          <FormField
            label="Ruta completa de la carpeta"
            error={destErr}
            hint="Ruta absoluta de este computador, por ejemplo D:\Respaldos (no se aceptan carpetas de red). El programa comprueba que exista y que pueda escribir en ella."
          >
            {(p) => <TextInput {...p} autoComplete="off" spellCheck={false} maxLength={500} value={custom} onChange={(e) => setCustom(e.target.value)} />}
          </FormField>
        </div>
      ) : null}
      <label className="flex items-start gap-3 text-base text-ink">
        <input type="checkbox" className="mt-1 h-5 w-5 shrink-0 accent-[var(--color-primary)]" checked={ack} onChange={(e) => setAck(e.target.checked)} />
        <span>Entiendo que si olvido la frase de paso no podré recuperar este respaldo.</span>
      </label>
      {err ? (
        <p role="alert" className="text-small font-semibold text-sem-error-fg">
          {err}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={creating} loadingLabel="Creando respaldo...">
          Crear respaldo
        </Button>
        <Button variant="secondary" onClick={() => setOpen(false)} disabled={creating}>
          Cancelar
        </Button>
      </div>
    </form>
    {gate.dialog}
    </>
  );
}

/** Importar un respaldo hecho en otro equipo (POST multipart, un solo archivo). */
function ImportBackup({ onImported }: { onImported: (b: Backup) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState<string>();
  const [imported, setImported] = useState<Backup | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const imp = useAction<File, Backup>({
    run: (f) => {
      const form = new FormData();
      form.append('archivo', f);
      return api.upload<Backup>(`${ENDPOINT}/import`, form);
    },
    invalidate: ['backups'],
    errorTitle: 'No se pudo importar el respaldo',
    onDone: (b) => {
      setImported(b);
      setFile(null);
      if (input.current) input.current.value = '';
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!file) return setErr('Elija el archivo del respaldo que quiere importar.');
    setErr(undefined);
    setImported(null);
    imp.mutate(file, { onError: (error) => setErr(userMessage(error)) });
  };
  return (
    <form onSubmit={submit} noValidate className="space-y-3" aria-label="Importar respaldo de otro equipo">
      <FormField label="Archivo del respaldo" error={err} hint="Un solo archivo, hecho por Perchas en otro equipo. Seguirá cifrado: para usarlo necesitará su frase de paso.">
        {(p) => <input {...p} ref={input} type="file" className="field-control" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />}
      </FormField>
      <Button type="submit" variant="secondary" loading={imp.isPending} loadingLabel="Importando...">
        Importar respaldo
      </Button>
      {imported ? (
        <div role="status" className="rounded-md bg-sem-exito-bg p-3 text-small font-semibold text-sem-exito-fg">
          <p>
            Respaldo importado{imported.creado_en ? ` (${formatDateTime(imported.creado_en)})` : ''}. Ya aparece en la lista. Compruébelo con su frase de paso antes de restaurarlo.
          </p>
          {typeof imported.id === 'number' ? (
            <Button variant="secondary" className="mt-2" onClick={() => onImported(imported)}>
              Comprobar el respaldo importado
            </Button>
          ) : null}
        </div>
      ) : null}
    </form>
  );
}

/** Respaldos cifrados: crear, comprobar y restaurar (con confirmación reforzada). */
export default function Respaldos() {
  const toast = useToast();
  const q = useResource<Page<Backup>>('backups', ENDPOINT, { page_size: 50 });
  const [validating, setValidating] = useState<Backup | null>(null);
  const [vPass, setVPass] = useState('');
  const [result, setResult] = useState<BackupValidation | null>(null);
  const [target, setTarget] = useState<Backup | null>(null);
  const [rPass, setRPass] = useState('');
  const [word, setWord] = useState('');

  const validate = useAction<{ id: number; frase?: string }, BackupValidation>({
    run: ({ id, frase }) => api.post<BackupValidation>(`${ENDPOINT}/${id}/validate`, frase ? { frase_de_paso: frase } : {}),
    invalidate: ['backups'],
    errorTitle: 'No se pudo comprobar el respaldo',
    onDone: (r) => {
      setResult(r);
      setValidating(null);
      setVPass('');
    },
  });

  const restore = async (codigo: string | undefined) => {
    if (!target) return;
    const r = await api.post<RestoreResult>(`${ENDPOINT}/${target.id}/restore`, {
      confirmacion: word.trim(),
      frase_de_paso: rPass,
      ...(codigo ? { codigo } : {}),
    });
    setTarget(null);
    setRPass('');
    setWord('');
    toast.push({
      tone: 'aviso',
      title: 'Respaldo restaurado',
      message: `La automatización quedó en pausa. Revise las conexiones: las claves no se restauran.${r.trabajos_omitidos ? ` Se omitieron ${r.trabajos_omitidos} trabajos.` : ''}`,
    });
    window.setTimeout(() => window.location.reload(), 2500);
  };

  const rowActions = (b: Backup) => (
    <div className="flex flex-wrap gap-2">
      <Button variant="secondary" className="px-3 text-small" onClick={() => { setResult(null); setValidating(b); }}>
        Comprobar{' '}<span className="sr-only">el respaldo del {formatDateTime(b.creado_en)}</span>
      </Button>
      <Button variant="danger" className="px-3 text-small" onClick={() => setTarget(b)}>
        Restaurar{' '}<span className="sr-only">el respaldo del {formatDateTime(b.creado_en)}</span>
      </Button>
    </div>
  );
  const state = (b: Backup) => (b.valido === null ? 'Sin comprobar' : b.valido ? 'Completo' : 'Con problemas');

  const columns: Column<Backup>[] = [
    { key: 'fecha', header: 'Fecha', cell: (b) => formatDateTime(b.creado_en) },
    { key: 'tamano', header: 'Tamaño', align: 'right', cell: (b) => formatBytes(b.tamano_bytes) },
    { key: 'valido', header: 'Comprobación', cell: state },
    { key: 'acciones', header: 'Acciones', cell: rowActions },
  ];

  return (
    <>
      <PageHeader eyebrow="Sistema" title="Respaldos" description="Copias cifradas de sus datos. Úselas si el computador falla o si algo se daña." />
      <div className="space-y-6">
        <div className="rounded-md border border-[color-mix(in_srgb,var(--color-primary)_14%,transparent)] bg-primary-soft px-4 py-3 text-small text-ink">
          <p className="font-semibold">{AVISO_RESPALDOS.title}</p>
          <p className="mt-1">{AVISO_RESPALDOS.text}</p>
        </div>

        <Card title="Crear un respaldo">
          <CreateBackup />
        </Card>

        <Card title="Importar respaldo de otro equipo">
          <ImportBackup onImported={(b) => { setResult(null); setValidating(b); }} />
        </Card>

        {result ? (
          <section aria-label="Resultado de la comprobación" role="status" className={`rounded-lg border-2 p-4 ${result.valido ? 'border-sem-exito-fg bg-sem-exito-bg text-sem-exito-fg' : 'border-sem-error-fg bg-sem-error-bg text-sem-error-fg'}`}>
            <p className="text-base font-semibold">
              {result.valido ? 'El respaldo está completo' : 'El respaldo tiene problemas'} (verificación {result.verificacion === 'completa' ? 'completa' : 'rápida por huella'}).
            </p>
            {[...result.problemas, ...result.avisos].length > 0 ? (
              <ul className="mt-1 list-disc pl-5 text-small">
                {[...result.problemas, ...result.avisos].map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            ) : null}
          </section>
        ) : null}

        <ResourceView
          query={q}
          endpoint={ENDPOINT}
          notConnected={{ title: 'Los respaldos aún no están conectados', description: 'Falta conectar los respaldos con el programa.', motif: 'rollo' }}
          empty={{ title: 'Todavía no hay respaldos', description: 'Cree el primero con el botón «Crear respaldo ahora».', motif: 'rollo' }}
          isEmpty={(d) => d.items.length === 0}
        >
          {(d) => (
            <DataTable
              caption="Respaldos"
              columns={columns}
              rows={d.items}
              getRowKey={(b) => String(b.id)}
              renderCard={(b) => (
                <div className="space-y-2">
                  <p className="text-base font-semibold">{formatDateTime(b.creado_en)}</p>
                  <p className="text-small text-ink-2">
                    {formatBytes(b.tamano_bytes)} · {state(b)}
                  </p>
                  {rowActions(b)}
                </div>
              )}
            />
          )}
        </ResourceView>
      </div>

      {validating ? (
        <ValidateDialog
          backup={validating}
          pass={vPass}
          setPass={setVPass}
          busy={validate.isPending}
          onRun={(frase) => validate.mutate({ id: validating.id, frase })}
          onClose={() => { setValidating(null); setVPass(''); }}
        />
      ) : null}

      <ConfirmationCodeDialog
        open={target !== null}
        accion="restaurar_respaldo"
        title="¿Restaurar este respaldo?"
        description={target ? `Va a reemplazar TODOS los datos actuales por los del respaldo del ${formatDateTime(target.creado_en)}.` : ''}
        warning="Se crea antes una copia de lo actual, la automatización queda en pausa y las claves de Claude, Composio y Google no se restauran: habrá que volver a conectarlas."
        confirmLabel="Restaurar respaldo"
        allowWithoutCode
        extraValid={rPass.length > 0 && word.trim() === RESTORE_WORD}
        onSubmit={restore}
        onClose={() => { setTarget(null); setRPass(''); setWord(''); }}
      >
        <FormField label="Frase de paso del respaldo">
          {(p) => <TextInput {...p} type="password" autoComplete="off" value={rPass} onChange={(e) => setRPass(e.target.value)} />}
        </FormField>
        <FormField label={`Para continuar, escriba ${RESTORE_WORD}`}>
          {(p) => <TextInput {...p} autoComplete="off" autoCapitalize="characters" spellCheck={false} value={word} onChange={(e) => setWord(e.target.value)} />}
        </FormField>
      </ConfirmationCodeDialog>
    </>
  );
}


function ValidateDialog({
  backup,
  pass,
  setPass,
  busy,
  onRun,
  onClose,
}: {
  backup: Backup;
  pass: string;
  setPass: (v: string) => void;
  busy: boolean;
  onRun: (frase?: string) => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useFocusTrap(ref, true, onClose, '[data-initial-focus]');
  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-[var(--scrim)]" aria-hidden="true" onClick={onClose} />
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby="validar-titulo" tabIndex={-1} className="relative w-full max-w-md rounded-xl border border-line bg-surface p-6 shadow-modal">
        <h2 id="validar-titulo" className="text-h2 font-semibold text-ink">
          Comprobar el respaldo del {formatDateTime(backup.creado_en)}
        </h2>
        <p className="mt-2 text-base text-ink-2">
          Sin la frase de paso se hace una comprobación rápida (que el archivo no se haya dañado). Con la frase se abre y se revisa por completo.
        </p>
        <div className="mt-4">
          <FormField label="Frase de paso (opcional)">
            {(p) => <TextInput {...p} type="password" autoComplete="off" value={pass} onChange={(e) => setPass(e.target.value)} />}
          </FormField>
        </div>
        <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" onClick={onClose} data-initial-focus disabled={busy}>
            Cancelar
          </Button>
          <Button onClick={() => onRun(pass || undefined)} loading={busy} loadingLabel="Comprobando...">
            Comprobar
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
