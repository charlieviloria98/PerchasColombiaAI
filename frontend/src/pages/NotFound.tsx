import { Link } from 'react-router-dom';
import { ArrowLeft, Search } from 'lucide-react';
import { EmptyState } from '../components/ui/EmptyState';
import { PageHeader } from '../components/ui/PageParts';

export default function NotFound() {
  return (
    <>
      <PageHeader eyebrow="Error 404" title="Página no encontrada" />
      <div className="overflow-hidden rounded-lg border border-line bg-surface">
        <EmptyState
          title="No encontramos esa *página*"
          description="Puede que el enlace esté mal escrito o que la página ya no exista. Vuelva al inicio o use la búsqueda."
          motif="aguja"
          className="py-16"
          action={
            <div className="flex flex-col items-center gap-4">
              <Link to="/" className="btn-link-primary">
                <ArrowLeft size={18} aria-hidden="true" />
                Ir al Dashboard
              </Link>
              <p className="flex items-center gap-2 text-small text-ink-2">
                <Search size={16} aria-hidden="true" />
                Para buscar cualquier sección pulse
                <kbd className="rounded-sm border border-line-strong bg-surface-2 px-1.5 py-0.5 font-mono text-chip text-ink">Ctrl K</kbd>
                o
                <kbd className="rounded-sm border border-line-strong bg-surface-2 px-1.5 py-0.5 font-mono text-chip text-ink">⌘ K</kbd>
              </p>
            </div>
          }
        />
      </div>
    </>
  );
}
