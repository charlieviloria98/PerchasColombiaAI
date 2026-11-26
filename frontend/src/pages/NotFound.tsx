import { Link } from 'react-router-dom';
import { EmptyState } from '../components/ui/EmptyState';
import { PageHeader } from '../components/ui/PageParts';

export default function NotFound() {
  return (
    <>
      <PageHeader title="Página no encontrada" />
      <EmptyState
        title="Esta página no existe"
        description="Puede que el enlace esté mal escrito. Vuelva al Dashboard para continuar."
        motif="aguja"
        action={
          <Link to="/" className="inline-flex min-h-touch items-center rounded-md bg-primary px-4 font-semibold text-primary-on hover:bg-primary-hover">
            Ir al Dashboard
          </Link>
        }
      />
    </>
  );
}
