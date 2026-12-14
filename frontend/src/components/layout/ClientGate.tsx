import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeftRight, Building2, Hourglass, LockKeyhole } from 'lucide-react';
import { logout } from '../../api/auth';
import type { Sesion } from '../../api/auth';
import { Button } from '../ui/Button';

/**
 * Pantallas que reemplazan el contenido cuando no hay un panel que mostrar
 * (login multicliente, Etapa 1): sin cliente elegido, cliente en preparación o sección
 * exclusiva del administrador.
 */
function Block({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <section className="card mx-auto mt-6 max-w-xl text-center" aria-labelledby="bloqueo-titulo">
      <div className="mx-auto mb-4 inline-flex h-14 w-14 items-center justify-center rounded-full bg-primary-soft text-primary">
        {icon}
      </div>
      <h1 id="bloqueo-titulo" className="font-display text-h2 font-semibold text-ink">
        {title}
      </h1>
      <div className="mt-3 space-y-4 text-base text-ink-2">{children}</div>
    </section>
  );
}

export function NoClientPanel({ session }: { session: Sesion }) {
  const admin = session.usuario.rol === 'admin';
  const client = session.cliente_activo;
  if (admin && client === null) {
    return (
      <Block icon={<Building2 size={28} aria-hidden="true" />} title="Elija un cliente">
        <p>Para ver un panel, entre a Clientes y pulse «Entrar al panel» en el cliente que quiere revisar.</p>
        <p>
          <Link to="/clientes" className="font-semibold text-primary underline underline-offset-[3px]">
            Ir a Clientes
          </Link>
        </p>
      </Block>
    );
  }
  return (
    <Block icon={<Hourglass size={28} aria-hidden="true" />} title={`${client?.nombre ?? 'Este cliente'} está en preparación`}>
      <p>
        Su panel se habilitará cuando sus datos queden separados de los de los demás clientes. Mientras tanto no se
        muestra información de nadie más.
      </p>
      {admin ? (
        <p>
          <Link to="/clientes" className="inline-flex items-center gap-2 font-semibold text-primary underline underline-offset-[3px]">
            <ArrowLeftRight size={16} aria-hidden="true" />
            Volver a Clientes
          </Link>
        </p>
      ) : (
        <Button variant="secondary" onClick={() => void logout()}>
          Cerrar sesión
        </Button>
      )}
    </Block>
  );
}

export function AdminOnlyPanel() {
  return (
    <Block icon={<LockKeyhole size={28} aria-hidden="true" />} title="Sección del administrador">
      <p>Esta sección solo la puede usar el administrador de la plataforma. Si necesita un cambio aquí, pídaselo.</p>
      <p>
        <Link to="/" className="font-semibold text-primary underline underline-offset-[3px]">
          Volver al inicio
        </Link>
      </p>
    </Block>
  );
}

/** Franja discreta para el administrador: qué panel está viendo y cómo cambiarlo. */
export function ViewingAsBar({ session }: { session: Sesion }) {
  const client = session.cliente_activo;
  if (session.usuario.rol !== 'admin' || !client) return null;
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface-2 px-4 py-2.5 text-small text-ink-2">
      <p>
        <span className="eyebrow mr-2 text-accent">Viendo como</span>
        <span className="font-semibold text-ink">{client.nombre}</span>
      </p>
      <Link to="/clientes" className="inline-flex min-h-touch items-center gap-1.5 font-semibold text-primary hover:underline">
        <ArrowLeftRight size={15} aria-hidden="true" />
        Cambiar de cliente
      </Link>
    </div>
  );
}
