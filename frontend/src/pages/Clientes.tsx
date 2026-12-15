import { useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { Building2, LogIn, Plus, ShieldCheck, Trash2, UserPlus } from 'lucide-react';
import { CLIENTS_KEY, adminApi, useClients, useSession, useSetActiveClient } from '../api/auth';
import type { ClienteAdmin, UsuarioAdmin } from '../api/auth';
import { userMessage } from '../api/client';
import { Button } from '../components/ui/Button';
import { useCodeGate } from '../components/ui/CodeGate';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import { FormField, TextInput } from '../components/ui/FormField';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { useToast } from '../components/ui/Toast';
import { AVISO_BORRAR_CLIENTE, AVISO_CREAR_CLIENTE } from '../legal/avisos';
import { cn, formatDateTime } from '../lib/format';

type Pending =
  | { kind: 'suspender'; client: ClienteAdmin }
  | { kind: 'borrar'; client: ClienteAdmin }
  | { kind: 'quitar'; user: UsuarioAdmin };

/** Cliente de la plataforma (Perchas): no se puede borrar desde aquí. */
const PLATFORM_CLIENT_ID = 1;

function dialogText(pending: Pending | null) {
  if (pending?.kind === 'suspender') {
    return {
      title: `¿Suspender el acceso de ${pending.client.nombre}?`,
      description: 'Sus personas salen de inmediato y no podrán volver a entrar hasta que lo reactive.',
      keeps: 'No se borra ningún dato ni se detienen las publicaciones programadas.',
      confirmLabel: 'Suspender',
    };
  }
  if (pending?.kind === 'borrar') {
    return {
      title: `¿Borrar ${pending.client.nombre} y todos sus datos?`,
      description: AVISO_BORRAR_CLIENTE,
      confirmLabel: 'Borrar para siempre',
      requireText: pending.client.nombre,
    };
  }
  return {
    title: `¿Borrar el acceso de ${pending?.kind === 'quitar' ? pending.user.correo : ''}?`,
    description: 'Esa persona sale de inmediato y ya no podrá entrar con Google.',
    confirmLabel: 'Borrar acceso',
  };
}

function Chip({ tone, children }: { tone: 'ok' | 'off' | 'info'; children: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full px-2.5 py-0.5 text-chip font-semibold',
        tone === 'ok' && 'bg-sem-exito-bg text-sem-exito-fg',
        tone === 'off' && 'bg-sem-error-bg text-sem-error-fg',
        tone === 'info' && 'bg-sem-aviso-bg text-sem-aviso-fg',
      )}
    >
      {children}
    </span>
  );
}

function UserRow({
  user,
  onToggle,
  onRemove,
  busy,
}: {
  user: UsuarioAdmin;
  onToggle: () => void;
  onRemove: () => void;
  busy: boolean;
}) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3">
      <div className="min-w-0">
        <p className="truncate font-semibold text-ink">{user.nombre || user.correo}</p>
        {user.nombre ? <p className="truncate text-small text-ink-2">{user.correo}</p> : null}
        <p className="text-small text-ink-muted">
          {user.ultimo_acceso ? `Último acceso: ${formatDateTime(user.ultimo_acceso)}` : 'Aún no ha entrado'}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Chip tone={user.activo ? 'ok' : 'off'}>{user.activo ? 'Con acceso' : 'Sin acceso'}</Chip>
        <Button variant="tertiary" disabled={busy} onClick={onToggle}>
          {user.activo ? 'Quitar acceso' : 'Devolver acceso'}
        </Button>
        <Button
          variant="tertiary"
          disabled={busy}
          onClick={onRemove}
          aria-label={`Borrar a ${user.correo}`}
          icon={<Trash2 size={16} aria-hidden="true" />}
        >
          Borrar
        </Button>
      </div>
    </li>
  );
}

function AddUserForm({
  label,
  onAdd,
}: {
  label: string;
  /** `reset` limpia el formulario; sirve cuando el alta termina después (código de confirmación). */
  onAdd: (correo: string, nombre: string, reset: () => void) => Promise<boolean>;
}) {
  const [correo, setCorreo] = useState('');
  const [nombre, setNombre] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!/^\S+@\S+\.\S+$/.test(correo.trim())) {
      setError('Escriba un correo válido, por ejemplo nombre@gmail.com.');
      return;
    }
    setError(null);
    setSaving(true);
    const reset = () => {
      setCorreo('');
      setNombre('');
    };
    const done = await onAdd(correo.trim(), nombre.trim(), reset);
    setSaving(false);
    if (done) reset();
  };
  return (
    <form onSubmit={(e) => void submit(e)} className="mt-4 grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end" aria-label={label}>
      <FormField label="Correo de Google" error={error}>
        {(p) => (
          <TextInput
            {...p}
            type="email"
            autoComplete="off"
            value={correo}
            onChange={(e) => setCorreo(e.target.value)}
            placeholder="nombre@gmail.com"
          />
        )}
      </FormField>
      <FormField label="Nombre (opcional)">
        {(p) => <TextInput {...p} value={nombre} onChange={(e) => setNombre(e.target.value)} maxLength={120} />}
      </FormField>
      <Button type="submit" loading={saving} loadingLabel="Agregando…" icon={<UserPlus size={18} aria-hidden="true" />}>
        Dar acceso
      </Button>
    </form>
  );
}

/**
 * Clientes de la plataforma (solo administrador). Cada cliente tiene sus correos autorizados,
 * que entran con «Continuar con Google». «Entrar al panel» cambia el panel que se está viendo.
 */
export default function Clientes() {
  const query = useClients();
  const session = useSession();
  const setActive = useSetActiveClient();
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const gate = useCodeGate();
  const [nuevo, setNuevo] = useState('');
  const [nuevoError, setNuevoError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const [busy, setBusy] = useState(false);
  const activeId = session.data?.cliente_activo?.id ?? null;
  const dialog = dialogText(pending);

  const refresh = () => qc.invalidateQueries({ queryKey: CLIENTS_KEY });
  const fail = (err: unknown) => toast.push({ tone: 'error', title: 'No se pudo', message: userMessage(err) });

  const createClient = async (e: FormEvent) => {
    e.preventDefault();
    if (!nuevo.trim()) {
      setNuevoError('Escriba el nombre del cliente.');
      return;
    }
    setNuevoError(null);
    setCreating(true);
    try {
      await adminApi.createClient(nuevo.trim());
      setNuevo('');
      toast.push({ tone: 'exito', title: 'Cliente creado', message: 'Ahora dele acceso a sus correos.' });
      await refresh();
    } catch (err) {
      setNuevoError(userMessage(err));
    } finally {
      setCreating(false);
    }
  };

  const addClientUser = async (client: ClienteAdmin, correo: string, nombre: string) => {
    try {
      await adminApi.addClientUser(client.id, correo, nombre);
      toast.push({ tone: 'exito', title: 'Acceso creado', message: `${correo} ya puede entrar con Google.` });
      await refresh();
      return true;
    } catch (err) {
      fail(err);
      return false;
    }
  };

  const addAdmin = async (correo: string, nombre: string, reset: () => void) => {
    // El alta puede terminar después, en el diálogo del código: el formulario se limpia con reset().
    await gate.attempt('gestionar_administradores', (codigo) => adminApi.addAdmin(correo, nombre, codigo), {
      onSuccess: () => {
        reset();
        toast.push({ tone: 'exito', title: 'Administrador agregado', message: `${correo} ya puede entrar con Google.` });
        void refresh();
      },
      onError: fail,
    });
    return false;
  };

  const toggleUser = (user: UsuarioAdmin) => {
    const run = (codigo?: string) => adminApi.setUserActive(user.id, !user.activo, codigo);
    const onSuccess = () => void refresh();
    if (user.rol === 'admin') void gate.attempt('gestionar_administradores', run, { onSuccess, onError: fail });
    else run().then(onSuccess, fail);
  };

  const enter = (client: ClienteAdmin) => {
    setActive.mutate(client.id, {
      onSuccess: () => navigate('/'),
      onError: fail,
    });
  };

  const confirmPending = async () => {
    if (!pending) return;
    setBusy(true);
    try {
      if (pending.kind === 'suspender') {
        await adminApi.setClientState(pending.client.id, 'suspendido');
        toast.push({ tone: 'aviso', title: 'Acceso suspendido', message: `${pending.client.nombre} ya no puede entrar.` });
        if (pending.client.id === activeId) await session.refetch();
      } else if (pending.kind === 'borrar') {
        const { id, nombre } = pending.client;
        await gate.attempt('borrar_cliente', (codigo) => adminApi.deleteClient(id, nombre, codigo), {
          confirmLabel: 'Borrar para siempre',
          onSuccess: () => {
            toast.push({ tone: 'aviso', title: 'Cliente borrado', message: `Se borraron ${nombre} y todos sus datos.` });
            void refresh();
            if (id === activeId) void session.refetch();
          },
          onError: fail,
        });
      } else if (pending.user.rol === 'admin') {
        const id = pending.user.id;
        await gate.attempt('gestionar_administradores', (codigo) => adminApi.deleteUser(id, codigo), { onError: fail });
      } else {
        await adminApi.deleteUser(pending.user.id);
      }
      await refresh();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
      setPending(null);
    }
  };

  return (
    <>
      <PageHeader
        title="Clientes"
        description="Cada cliente es un negocio que usa la plataforma. Sus personas entran con «Continuar con Google» usando el correo que usted registre aquí."
      />

      <Card title="Nuevo cliente" className="mb-6">
        <p className="mb-4 max-w-prose text-small text-ink-2">{AVISO_CREAR_CLIENTE}</p>
        <form onSubmit={(e) => void createClient(e)} className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end" aria-label="Crear cliente">
          <FormField
            label="Nombre del negocio"
            hint="Cada cliente tiene sus propios datos, conexiones, claves y respaldos. Después entre a su panel y conecte sus cuentas."
            error={nuevoError}
          >
            {(p) => <TextInput {...p} value={nuevo} onChange={(e) => setNuevo(e.target.value)} maxLength={120} />}
          </FormField>
          <Button type="submit" loading={creating} loadingLabel="Creando…" icon={<Plus size={18} aria-hidden="true" />}>
            Crear cliente
          </Button>
        </form>
      </Card>

      <ResourceView
        query={query}
        endpoint="/api/admin/clientes"
        notConnected={{ title: 'Falta actualizar el programa', description: 'Esta versión del programa no administra clientes.' }}
        empty={{ title: 'Todavía no hay clientes', description: 'Cree el primero con el formulario de arriba.' }}
        isEmpty={(d) => d.clientes.length === 0 && d.administradores.length === 0}
      >
        {(data) => (
          <div className="space-y-6">
            {data.clientes.map((client) => {
              const viewing = client.id === activeId;
              const suspended = client.estado === 'suspendido';
              return (
                <section key={client.id} className="card" aria-labelledby={`cliente-${client.id}`}>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <span className="mt-0.5 inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary-soft text-primary">
                        <Building2 size={20} aria-hidden="true" />
                      </span>
                      <div>
                        <h2 id={`cliente-${client.id}`} className="text-h3 font-semibold text-ink">
                          {client.nombre}
                        </h2>
                        <p className="text-small text-ink-muted">Cliente n.º {client.id}</p>
                        <div className="mt-1 flex flex-wrap gap-2">
                          <Chip tone={suspended ? 'off' : 'ok'}>{suspended ? 'Suspendido' : 'Activo'}</Chip>
                          <Chip tone={client.operativo ? 'ok' : 'info'}>
                            {client.operativo ? 'Datos propios' : 'En preparación'}
                          </Chip>
                        </div>
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {suspended ? (
                        <>
                          {client.id !== PLATFORM_CLIENT_ID && (
                            <Button
                              variant="tertiary"
                              icon={<Trash2 size={18} aria-hidden="true" />}
                              disabled={busy}
                              onClick={() => setPending({ kind: 'borrar', client })}
                            >
                              Borrar cliente
                            </Button>
                          )}
                          <Button
                            variant="secondary"
                            disabled={busy}
                            onClick={() => {
                              setBusy(true);
                              adminApi
                                .setClientState(client.id, 'activo')
                                .then(() => refresh(), fail)
                                .finally(() => setBusy(false));
                            }}
                          >
                            Reactivar
                          </Button>
                        </>
                      ) : (
                        <>
                          <Button variant="tertiary" onClick={() => setPending({ kind: 'suspender', client })}>
                            Suspender acceso
                          </Button>
                          <Button
                            variant={viewing ? 'secondary' : 'primary'}
                            icon={<LogIn size={18} aria-hidden="true" />}
                            loading={setActive.isPending && setActive.variables === client.id}
                            loadingLabel="Entrando…"
                            onClick={() => (viewing ? navigate('/') : enter(client))}
                          >
                            {viewing ? 'Ver su panel' : 'Entrar al panel'}
                          </Button>
                        </>
                      )}
                    </div>
                  </div>

                  <h3 className="eyebrow mt-6">Personas con acceso</h3>
                  {client.usuarios.length === 0 ? (
                    <p className="mt-2 text-base text-ink-2">Nadie tiene acceso todavía.</p>
                  ) : (
                    <ul className="mt-1 divide-y divide-line">
                      {client.usuarios.map((user) => (
                        <UserRow
                          key={user.id}
                          user={user}
                          busy={busy}
                          onToggle={() => toggleUser(user)}
                          onRemove={() => setPending({ kind: 'quitar', user })}
                        />
                      ))}
                    </ul>
                  )}
                  <AddUserForm label={`Dar acceso a ${client.nombre}`} onAdd={(c, n) => addClientUser(client, c, n)} />
                </section>
              );
            })}

            <section className="card" aria-labelledby="admins-titulo">
              <div className="flex items-start gap-3">
                <span className="mt-0.5 inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent">
                  <ShieldCheck size={20} aria-hidden="true" />
                </span>
                <div>
                  <h2 id="admins-titulo" className="text-h3 font-semibold text-ink">
                    Administradores de la plataforma
                  </h2>
                  <p className="mt-1 text-base text-ink-2">
                    Ven a todos los clientes y manejan conexiones, claves, modo real y respaldos. Agregar o quitar uno pide el
                    código de confirmación. Active la verificación en 2 pasos en su cuenta de Google.
                  </p>
                </div>
              </div>
              {data.administradores.length === 0 ? (
                <p className="mt-4 text-base text-ink-2">
                  No hay administradores con Google. Créelo con scripts\Crear-Administrador.ps1.
                </p>
              ) : (
                <ul className="mt-2 divide-y divide-line">
                  {data.administradores.map((user) => (
                    <UserRow
                      key={user.id}
                      user={user}
                      busy={busy}
                      onToggle={() => toggleUser(user)}
                      onRemove={() => setPending({ kind: 'quitar', user })}
                    />
                  ))}
                </ul>
              )}
              <AddUserForm label="Agregar administrador" onAdd={addAdmin} />
            </section>
          </div>
        )}
      </ResourceView>

      <ConfirmDialog
        open={pending !== null}
        title={dialog.title}
        description={dialog.description}
        keeps={dialog.keeps}
        confirmLabel={dialog.confirmLabel}
        requireText={dialog.requireText}
        busy={busy}
        onConfirm={() => void confirmPending()}
        onCancel={() => setPending(null)}
      />
      {gate.dialog}
    </>
  );
}
