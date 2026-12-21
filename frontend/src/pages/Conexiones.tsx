import type { ReactNode } from 'react';
import { Bot, FolderTree, HardDrive, Map as MapIcon, Radio, Share2 } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { useSession } from '../api/auth';
import { AiCredentialsSection } from '../components/conexiones/AiCredentialsSection';
import { RealModeSection } from '../components/conexiones/RealModeSection';
import { ComposioSection } from '../components/conexiones/ComposioSection';
import { CategoryMapCard, DriveRootCard } from '../components/conexiones/DriveSetup';
import { GoogleSection } from '../components/conexiones/GoogleSection';
import { PageHeader } from '../components/ui/PageParts';
import { AVISO_CONEXIONES_CLIENTE } from '../legal/avisos';

/** Id de Perchas Colombia (cliente 1): la plataforma misma. */
const CLIENTE_PERCHAS_ID = 1;

/** Secciones en orden: índice lateral (escritorio) y anclas para saltar a cada una. */
const SECTIONS: { id: string; label: string; hint: string; Icon: LucideIcon; render: () => ReactNode }[] = [
  { id: 'google', label: 'Google', hint: 'Drive y Calendar', Icon: HardDrive, render: () => <GoogleSection /> },
  { id: 'carpeta-raiz', label: 'Carpeta raíz', hint: 'De dónde salen las fotos', Icon: FolderTree, render: () => <DriveRootCard /> },
  { id: 'categorias', label: 'Mapa de categorías', hint: 'Carpeta → categoría', Icon: MapIcon, render: () => <CategoryMapCard /> },
  { id: 'composio', label: 'Composio', hint: 'Instagram y Facebook', Icon: Share2, render: () => <ComposioSection /> },
  { id: 'ia', label: 'Inteligencia artificial', hint: 'Textos y propuestas', Icon: Bot, render: () => <AiCredentialsSection /> },
  { id: 'publicacion-real', label: 'Publicación real', hint: 'Simulador o de verdad', Icon: Radio, render: () => <RealModeSection /> },
];

/** Conexiones (Fase 7b): Google (Drive y Calendar), carpeta raíz, mapa de categorías y Composio. */
export default function Conexiones() {
  const cliente = useSession().data?.cliente_activo;
  const esOtroNegocio = cliente != null && cliente.id !== CLIENTE_PERCHAS_ID;
  return (
    <>
      <PageHeader
        eyebrow="Sistema"
        title="Conexiones"
        description="Aquí conecta Google Drive, Composio y la IA, y ve en qué redes se publica de verdad. Las claves se guardan solo en este computador y nunca se vuelven a mostrar."
      />
      {esOtroNegocio && (
        <p className="mb-6 max-w-prose rounded-md border border-[color-mix(in_srgb,var(--sem-aviso-fg)_28%,transparent)] bg-sem-aviso-bg px-4 py-3 text-small text-sem-aviso-fg">
          {AVISO_CONEXIONES_CLIENTE}
        </p>
      )}
      <div className="grid gap-8 xl:grid-cols-[14rem_minmax(0,1fr)]">
        {/* Índice de la página (estilo ajustes de Vercel/Linear): solo enlaces a anclas. */}
        <nav aria-label="Secciones de conexiones" className="hidden xl:block">
          <ol className="sticky top-24 space-y-0.5 border-l border-line">
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <a
                  href={`#${s.id}`}
                  className="group -ml-px flex min-h-touch items-start gap-3 border-l-2 border-transparent py-2 pl-4 pr-2 transition-colors duration-fast hover:border-line-strong hover:bg-overlay-hover"
                >
                  <s.Icon size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-ink-muted group-hover:text-brand-fg" />
                  <span className="min-w-0">
                    <span className="block text-small font-semibold text-ink-2 group-hover:text-ink">{s.label}</span>
                    <span className="block text-chip text-ink-muted">{s.hint}</span>
                  </span>
                </a>
              </li>
            ))}
          </ol>
        </nav>
        <div className="min-w-0 space-y-6">
          {SECTIONS.map((s) => (
            <div key={s.id} id={s.id} className="scroll-mt-24">
              {s.render()}
            </div>
          ))}
        </div>
      </div>
    </>
  );
}
