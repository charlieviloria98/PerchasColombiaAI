import { AiCredentialsSection } from '../components/conexiones/AiCredentialsSection';
import { RealModeSection } from '../components/conexiones/RealModeSection';
import { ComposioSection } from '../components/conexiones/ComposioSection';
import { CategoryMapCard, DriveRootCard } from '../components/conexiones/DriveSetup';
import { GoogleSection } from '../components/conexiones/GoogleSection';
import { PageHeader } from '../components/ui/PageParts';

/** Conexiones (Fase 7b): Google (Drive y Calendar), carpeta raíz, mapa de categorías y Composio. */
export default function Conexiones() {
  return (
    <>
      <PageHeader
        title="Conexiones"
        description="Aquí conecta Google Drive, Composio y la IA, y ve en qué redes se publica de verdad. Las claves se guardan solo en este computador y nunca se vuelven a mostrar."
      />
      <div className="space-y-6">
        <GoogleSection />
        <DriveRootCard />
        <CategoryMapCard />
        <ComposioSection />
        <AiCredentialsSection />
        <RealModeSection />
      </div>
    </>
  );
}
