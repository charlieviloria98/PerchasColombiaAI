import { MarkdownLite } from '../components/ui/MarkdownLite';
import { PageHeader } from '../components/ui/PageParts';
import { AVISO_PRIVACIDAD_PIE } from '../legal/avisos';
import politica from '../legal/politica-de-privacidad.md?raw';

/**
 * Política de tratamiento de datos (P-29). El texto sale de src/legal/politica-de-privacidad.md,
 * copia de docs/legal/politica-de-privacidad.md (BORRADOR pendiente de revisión legal).
 */
export default function Privacidad() {
  return (
    <>
      <PageHeader eyebrow="Información" title="Política de privacidad" description={AVISO_PRIVACIDAD_PIE} />
      <article aria-label="Texto de la política de privacidad" className="card max-w-4xl">
        <MarkdownLite source={politica} />
      </article>
    </>
  );
}
