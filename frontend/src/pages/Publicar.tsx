import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { api, userMessage } from '../api/client';
import { useIsSimulator, useResource } from '../api/hooks';
import { NETWORKS, NETWORK_LABELS } from '../api/types';
import type { DriveFile, NetworkId, Page } from '../api/types';
import { PostPreview } from '../components/PostPreview';
import { Button } from '../components/ui/Button';
import { FormField, SelectInput, TextInput } from '../components/ui/FormField';
import { Card, PageHeader } from '../components/ui/PageParts';
import { useToast } from '../components/ui/Toast';

interface FormErrors {
  archivo?: string;
  texto?: string;
  redes?: string;
  fecha?: string;
}

export default function Publicar() {
  const toast = useToast();
  const simulator = useIsSimulator();
  const files = useResource<Page<DriveFile>>('drive-files', '/api/drive/files', { page_size: 100 });
  const [archivo, setArchivo] = useState('');
  const [texto, setTexto] = useState('');
  const [redes, setRedes] = useState<NetworkId[]>([]);
  const [fecha, setFecha] = useState('');
  const [errors, setErrors] = useState<FormErrors>({});

  const validate = (): FormErrors => {
    const e: FormErrors = {};
    if (!archivo) e.archivo = 'Elija el archivo de Drive que quiere publicar.';
    if (texto.trim().length === 0) e.texto = 'Escriba el texto de la publicación.';
    if (redes.length === 0) e.redes = 'Elija al menos una red.';
    if (!fecha) e.fecha = 'Elija la fecha y la hora de la publicación.';
    else if (new Date(`${fecha}:00-05:00`).getTime() <= Date.now()) e.fecha = 'Elija una fecha y hora que todavía no hayan pasado.';
    return e;
  };

  const submit = useMutation({
    mutationFn: () =>
      api.post('/api/posts/manual', {
        drive_file_id: archivo,
        texto: texto.trim(),
        redes,
        programada_para: `${fecha}:00-05:00`,
      }),
    onSuccess: () => {
      toast.push({ tone: 'exito', title: 'Listo', message: 'La publicación quedó programada.' });
      setTexto('');
      setRedes([]);
      setFecha('');
      setArchivo('');
    },
    onError: (err) => toast.push({ tone: 'error', title: 'No se pudo programar', message: userMessage(err) }),
  });

  const fileItems = files.data?.items ?? [];
  const selectedFile = fileItems.find((f) => f.id === archivo);

  return (
    <>
      <PageHeader eyebrow="Hoy" title="Publicación manual" description="Elija un archivo de Drive, escriba el texto y decida en qué redes y cuándo sale." />
      <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
        <form
          noValidate
          className="card space-y-5"
          onSubmit={(ev) => {
            ev.preventDefault();
            const e = validate();
            setErrors(e);
            if (Object.keys(e).length === 0) submit.mutate();
          }}
        >
          <FormField
            label="Archivo de Drive"
            error={errors.archivo}
            hint={
              files.isLoading
                ? 'Buscando archivos...'
                : fileItems.length === 0
                  ? 'Todavía no hay archivos sincronizados desde Drive. Sincronice Drive en el Explorador de Drive.'
                  : undefined
            }
          >
            {(p) => (
              <SelectInput
                {...p}
                value={archivo}
                disabled={fileItems.length === 0}
                onChange={(e) => setArchivo(e.target.value)}
                onBlur={() => setErrors((x) => ({ ...x, archivo: archivo ? undefined : validate().archivo }))}
              >
                <option value="">Elija un archivo</option>
                {fileItems.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.nombre}
                  </option>
                ))}
              </SelectInput>
            )}
          </FormField>

          <FormField
            label="Texto de la publicación"
            error={errors.texto}
            hint={`${texto.length} caracteres. Los límites de cada red se mostrarán aquí cuando estén confirmados.`}
          >
            {(p) => (
              <textarea
                {...p}
                rows={5}
                value={texto}
                onChange={(e) => setTexto(e.target.value)}
                onBlur={() => setErrors((x) => ({ ...x, texto: texto.trim() ? undefined : validate().texto }))}
                className="field-control py-2 aria-[invalid=true]:border-2 aria-[invalid=true]:border-sem-error-fg"
              />
            )}
          </FormField>

          <fieldset>
            <legend className="mb-1 text-small font-semibold text-ink">Redes</legend>
            <div className="flex flex-wrap gap-2">
              {NETWORKS.map((n) => {
                const on = redes.includes(n);
                return (
                  <label
                    key={n}
                    className="inline-flex min-h-touch cursor-pointer items-center gap-2 rounded-full border border-line-strong bg-surface px-4 text-base transition-colors duration-fast hover:bg-surface-2 has-[:checked]:border-primary has-[:checked]:bg-primary-soft has-[:checked]:font-semibold has-[:checked]:text-brand-fg"
                  >
                    <input
                      type="checkbox"
                      checked={on}
                      onChange={() => setRedes((cur) => (on ? cur.filter((x) => x !== n) : [...cur, n]))}
                      className="h-5 w-5 accent-[var(--color-primary)]"
                    />
                    {NETWORK_LABELS[n]}
                  </label>
                );
              })}
            </div>
            {errors.redes ? <p className="mt-1 text-small font-semibold text-sem-error-fg">{errors.redes}</p> : null}
          </fieldset>

          <FormField label="Fecha y hora (hora de Bogotá)" error={errors.fecha}>
            {(p) => (
              <TextInput
                {...p}
                type="datetime-local"
                value={fecha}
                onChange={(e) => setFecha(e.target.value)}
                onBlur={() => setErrors((x) => ({ ...x, fecha: validate().fecha }))}
              />
            )}
          </FormField>

          <div className="flex justify-end">
            <Button type="submit" loading={submit.isPending} loadingLabel="Programando...">
              Programar publicación
            </Button>
          </div>
        </form>

        <Card title="Vista previa">
          <PostPreview
            text={texto}
            simulated={simulator}
            imageUrl={selectedFile?.miniatura_url ?? null}
            imageAlt={selectedFile ? `Vista previa de ${selectedFile.nombre}` : undefined}
          />
        </Card>
      </div>
    </>
  );
}
