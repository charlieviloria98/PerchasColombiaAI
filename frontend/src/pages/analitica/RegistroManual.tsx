import { useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../../api/client';
import { useResource } from '../../api/hooks';
import type { Page, Post } from '../../api/types';
import { useAction } from '../../api/panel';
import { Button } from '../../components/ui/Button';
import { FormField, SelectInput, TextInput } from '../../components/ui/FormField';
import { Card, ResourceView } from '../../components/ui/PageParts';
import { formatDateTime } from '../../lib/format';

const FIELDS = [
  { key: 'alcance', label: 'Alcance (personas que lo vieron)' },
  { key: 'interacciones', label: 'Interacciones' },
  { key: 'guardados', label: 'Guardados' },
  { key: 'comentarios', label: 'Comentarios' },
  { key: 'compartidos', label: 'Compartidos' },
  { key: 'vistas', label: 'Vistas (videos)' },
  { key: 'clics', label: 'Clics' },
] as const;
type FieldKey = (typeof FIELDS)[number]['key'];

/** Registro manual de métricas de WhatsApp y TikTok (redes asistidas: la app no las puede leer sola). */
export function RegistroManual() {
  const [red, setRed] = useState<'tiktok' | 'whatsapp'>('tiktok');
  const [post, setPost] = useState('');
  const [vals, setVals] = useState<Partial<Record<FieldKey, string>>>({});
  const [err, setErr] = useState<string>();
  const q = useResource<Page<Post>>('posts-manual-metrics', '/api/posts', { red, estado: 'publicado', page_size: 100 });
  const save = useAction<Record<string, number>>({
    run: (body) => api.post('/api/analytics/metrics/manual', body),
    invalidate: ['analytics-metrics', 'stats', 'reports'],
    okTitle: 'Métricas guardadas',
    okMessage: 'Se sumaron a las estadísticas de esa publicación.',
    errorTitle: 'No se pudieron guardar las métricas',
    onDone: () => setVals({}),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!post) return setErr('Elija la publicación a la que pertenecen las cifras.');
    const body: Record<string, number> = { publicacion_id: Number(post) };
    let any = false;
    for (const f of FIELDS) {
      const raw = (vals[f.key] ?? '').trim();
      if (raw === '') continue;
      if (!/^\d+$/.test(raw)) return setErr(`«${f.label}» debe ser un número entero, sin signos ni decimales.`);
      body[f.key] = Number(raw);
      any = true;
    }
    if (!any) return setErr('Escriba al menos una cifra.');
    setErr(undefined);
    save.mutate(body);
  };

  return (
    <Card title="Registrar métricas a mano">
      <p className="mb-4 max-w-prose text-base text-ink-2">
        WhatsApp y TikTok se publican a mano, así que sus cifras no llegan solas. Cópielas desde la propia aplicación y regístrelas aquí. Lo que no sepa, déjelo en blanco: no se inventa.
      </p>
      <form onSubmit={submit} noValidate className="space-y-4">
        <div className="grid gap-3 md:grid-cols-2">
          <FormField label="Red">
            {(p) => (
              <SelectInput {...p} value={red} onChange={(e) => { setRed(e.target.value as 'tiktok' | 'whatsapp'); setPost(''); }}>
                <option value="tiktok">TikTok</option>
                <option value="whatsapp">WhatsApp asistido</option>
              </SelectInput>
            )}
          </FormField>
          <FormField label="Publicación" error={err && !post ? err : undefined}>
            {(p) => (
              <SelectInput {...p} value={post} onChange={(e) => setPost(e.target.value)} disabled={q.isLoading}>
                <option value="">{q.isLoading ? 'Cargando...' : 'Elija una publicación'}</option>
                {(q.data?.items ?? []).map((it) => (
                  <option key={it.id} value={it.id}>
                    {(it.titulo ?? 'Sin título') + ' · ' + formatDateTime(it.publicada_en ?? it.programada_para)}
                  </option>
                ))}
              </SelectInput>
            )}
          </FormField>
        </div>
        {q.isError ? (
          <ResourceView query={q} endpoint="/api/posts" notConnected={{ title: 'Las publicaciones aún no están conectadas', description: 'Falta conectar la lista de publicaciones.' }} empty={{ title: '', description: '' }}>
            {() => null}
          </ResourceView>
        ) : null}
        {q.data && q.data.items.length === 0 ? (
          <p role="status" className="rounded-md bg-sem-info-bg p-3 text-small font-semibold text-sem-info-fg">
            Todavía no hay publicaciones de esta red marcadas como publicadas. Cuando publique a mano y la marque, aparecerá aquí.
          </p>
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {FIELDS.map((f) => (
            <FormField key={f.key} label={f.label}>
              {(p) => <TextInput {...p} inputMode="numeric" value={vals[f.key] ?? ''} onChange={(e) => setVals((v) => ({ ...v, [f.key]: e.target.value }))} className="num" />}
            </FormField>
          ))}
        </div>
        {err && post ? (
          <p role="alert" className="text-small font-semibold text-sem-error-fg">
            {err}
          </p>
        ) : null}
        <Button type="submit" loading={save.isPending} loadingLabel="Guardando...">
          Guardar métricas
        </Button>
      </form>
    </Card>
  );
}
