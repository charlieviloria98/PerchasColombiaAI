import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeftRight, Building2, Hourglass, LockKeyhole, Mail, PauseCircle } from 'lucide-react';
import { ADMIN_PATH, logout, suspensionReason } from '../../api/auth';
import type { Sesion } from '../../api/auth';
import { cn } from '../../lib/format';
import { Button } from '../ui/Button';

/**
 * Pantallas que reemplazan el contenido cuando no hay un panel que mostrar
 * (login multicliente): sin negocio elegido, negocio en preparación, cuenta suspendida o
 * sección exclusiva del administrador. Composición centrada con retícula de puntos tenue.
 */
function Block({
  icon,
  title,
  tone = 'neutral',
  children,
}: {
  icon: ReactNode;
  title: string;
  tone?: 'neutral' | 'aviso';
  children: ReactNode;
}) {
  return (
    <section className="relative isolate mx-auto mt-6 max-w-xl px-4 py-12 text-center" aria-labelledby="bloqueo-titulo">
      <div aria-hidden="true" className="grid-dots absolute inset-0 -z-10" />
      <div
        className={cn(
          'mx-auto mb-5 inline-flex h-16 w-16 items-center justify-center rounded-xl border border-line bg-surface',
          tone === 'aviso' ? 'text-sem-aviso-fg' : 'text-ink-2',
        )}
      >
        {icon}
      </div>
      <h1 id="bloqueo-titulo" className="font-serif text-hero-xs text-ink sm:text-hero-sm">
        {title}
      </h1>
      <div className="mx-auto mt-3 max-w-[52ch] space-y-4 text-base text-ink-2">{children}</div>
    </section>
  );
}

const LINK = 'inline-flex min-h-touch items-center gap-2 font-semibold text-brand-fg underline decoration-1 underline-offset-[3px] hover:no-underline';

export function NoClientPanel({ session }: { session: Sesion }) {
  const admin = session.usuario.rol === 'admin';
  const client = session.cliente_activo;
  if (admin && client === null) {
    return (
      <Block icon={<Building2 size={32} strokeWidth={1.75} aria-hidden="true" />} title="Elija un negocio">
        <p>Para ver un panel, vaya a Administración y pulse «Entrar como administrador» en el negocio que quiere revisar.</p>
        <p>
          <Link to={ADMIN_PATH} className={LINK}>
            Ir a Administración
          </Link>
        </p>
      </Block>
    );
  }
  return (
    <Block icon={<Hourglass size={32} strokeWidth={1.75} aria-hidden="true" />} title={`${client?.nombre ?? 'Este cliente'} está en preparación`}>
      <p>
        Su panel se habilitará cuando sus datos queden separados de los de los demás clientes. Mientras tanto no se
        muestra información de nadie más.
      </p>
      {admin ? (
        <p>
          <Link to={ADMIN_PATH} className={LINK}>
            <ArrowLeftRight size={16} aria-hidden="true" />
            Volver a Administración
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

/**
 * Cuenta suspendida (docs/DISENO-REDXORIA.md 8.2): tranquiliza (no se perdió nada), muestra el
 * motivo si el administrador lo dejó y ofrece cerrar sesión o escribir al administrador.
 */
export function CuentaSuspendida({ session }: { session: Sesion }) {
  const client = session.cliente_activo;
  const empresa = client?.nombre ?? 'este negocio';
  const motivo = suspensionReason(client);
  const admin = session.usuario.rol === 'admin';
  return (
    <Block icon={<PauseCircle size={32} strokeWidth={1.75} aria-hidden="true" />} title="Cuenta suspendida" tone="aviso">
      <p>El acceso de {empresa} está en pausa. Sus datos están guardados y no se perdió nada.</p>
      {motivo ? <p className="note text-left">Motivo: {motivo}</p> : null}
      <div className="flex flex-col items-center gap-2 pt-2 sm:flex-row sm:justify-center">
        {admin ? (
          <Link to={ADMIN_PATH} className={LINK}>
            <ArrowLeftRight size={16} aria-hidden="true" />
            Volver a Administración
          </Link>
        ) : (
          <>
            <Button variant="secondary" onClick={() => void logout()}>
              Cerrar sesión
            </Button>
            <a href="mailto:redxoria@gmail.com" className={LINK}>
              <Mail size={16} aria-hidden="true" />
              Escribir al administrador
            </a>
          </>
        )}
      </div>
    </Block>
  );
}

export function AdminOnlyPanel() {
  return (
    <Block icon={<LockKeyhole size={32} strokeWidth={1.75} aria-hidden="true" />} title="Sección del administrador">
      <p>Esta sección solo la puede usar el administrador de la plataforma. Si necesita un cambio aquí, pídaselo.</p>
      <p>
        <Link to="/" className={LINK}>
          Volver al inicio
        </Link>
      </p>
    </Block>
  );
}

/** Franja para el administrador de la plataforma: qué negocio está viendo y cómo volver a Administración. */
export function ViewingAsBar({ session }: { session: Sesion }) {
  const client = session.cliente_activo;
  if (session.usuario.rol !== 'admin' || !client) return null;
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface px-4 py-1 text-small text-ink-2">
      <p className="flex min-w-0 items-center gap-2">
        <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />
        <span className="eyebrow text-brand-fg">Viendo como</span>
        <span className="truncate font-semibold text-ink">{client.nombre}</span>
      </p>
      <Link to={ADMIN_PATH} className="inline-flex min-h-touch items-center gap-1.5 font-semibold text-ink-2 hover:text-ink">
        <ArrowLeftRight size={15} aria-hidden="true" />
        Volver a Administración
      </Link>
    </div>
  );
}
