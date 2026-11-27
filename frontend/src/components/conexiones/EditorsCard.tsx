import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../../api/client';
import { useResource } from '../../api/hooks';
import { useAction } from '../../api/panel';
import { Button } from '../ui/Button';
import { FormField } from '../ui/FormField';
import { Card, ResourceView } from '../ui/PageParts';

const PATH = '/api/master-document/editors';
const MAX_EDITORS = 50;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

interface Editors {
  correos: string[];
}

/** Parte el texto (un correo por línea, o separados por coma o punto y coma), sin repetidos. */
export function parseEmails(text: string): string[] {
  const seen = new Set<string>();
  for (const raw of text.split(/[\n,;]+/)) {
    const v = raw.trim().toLowerCase();
    if (v) seen.add(v);
  }
  return [...seen];
}

function EditorsForm({ initial }: { initial: string[] }) {
  const [text, setText] = useState(initial.join('\n'));
  const [err, setErr] = useState<string>();
  useEffect(() => setText(initial.join('\n')), [initial]);
  const save = useAction<string[]>({
    run: (correos) => api.put<Editors>(PATH, { correos }),
    invalidate: ['master-document-editors', 'master-document-changes'],
    okTitle: 'Editores guardados',
    okMessage: 'Si alguien más edita el documento, el panel se lo avisará.',
    errorTitle: 'No se pudieron guardar los editores',
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const list = parseEmails(text);
    const bad = list.find((c) => !EMAIL.test(c));
    if (bad) return setErr(`«${bad}» no parece un correo. Escriba uno por línea, por ejemplo dueno@correo.com.`);
    if (list.length > MAX_EDITORS) return setErr(`Máximo ${MAX_EDITORS} correos.`);
    setErr(undefined);
    save.mutate(list);
  };
  return (
    <form noValidate onSubmit={submit} className="max-w-xl space-y-3" aria-label="Editores autorizados">
      <FormField label="Correos autorizados a editar el documento" hint="Uno por línea. Déjelo vacío si no quiere definir una lista." error={err}>
        {(p) => (
          <textarea {...p} rows={4} spellCheck={false} autoComplete="off" className="field-control" value={text} onChange={(e) => setText(e.target.value)} />
        )}
      </FormField>
      <Button type="submit" loading={save.isPending} loadingLabel="Guardando...">
        Guardar editores
      </Button>
    </form>
  );
}

/** Editores autorizados del documento maestro (C-04: solo el dueño debería poder editarlo). */
export function EditorsCard() {
  const q = useResource<Editors>('master-document-editors', PATH);
  return (
    <Card title="Editores autorizados">
      <div className="space-y-4">
        <p className="rounded-md bg-sem-info-bg p-3 text-small text-sem-info-fg">
          El documento maestro define los precios, promociones y condiciones que la IA usa para escribir. Por eso solo usted (el dueño) debería poder editarlo.
          Escriba aquí los correos que pueden hacerlo: si otra persona lo cambia, el panel lo marca como aviso y los cambios sensibles esperan su aprobación.
          Revise también en Google Docs que el documento no esté compartido con nadie más ni como «cualquiera con el enlace».
        </p>
        <ResourceView
          query={q}
          endpoint={PATH}
          fallback="cards"
          notConnected={{ title: 'Los editores aún no están conectados', description: 'Falta conectar esta lista con el programa.' }}
          empty={{ title: 'Sin datos', description: 'No se pudo leer la lista de editores.' }}
        >
          {(d) => <EditorsForm initial={d.correos} />}
        </ResourceView>
      </div>
    </Card>
  );
}
