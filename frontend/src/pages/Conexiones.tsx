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

/** Conexiones (Fase 7b): Google (Drive y Calendar), carpeta raíz, mapa de categorías y Composio. */
export default function Conexiones() {
  const cliente = useSession().data?.cliente_activo;
  const esOtroNegocio = cliente != null && cliente.id !== CLIENTE_PERCHAS_ID;
  return (
    <>
      <PageHeader
        title="Conexiones"
        description="Aquí conecta Google Drive, Composio y la IA, y ve en qué redes se publica de verdad. Las claves se guardan solo en este computador y nunca se vuelven a mostrar."
      />
      {esOtroNegocio && (
        <p className="mb-6 max-w-prose rounded-md bg-sem-aviso-bg px-4 py-3 text-small text-sem-aviso-fg">
          {AVISO_CONEXIONES_CLIENTE}
        </p>
      )}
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
