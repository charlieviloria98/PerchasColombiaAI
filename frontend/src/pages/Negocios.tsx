import { useEffect, useId, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ChevronRight, CircleCheck, CirclePause, Hourglass, LogIn, Plus, ShieldCheck, Trash2, UserPlus } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { CLIENTS_KEY, MOTIVO_MAX, adminApi, markViewingAs, supportsSuspensionReason, useClients, useSession, useSetActiveClient } from '../api/auth';
import type { ClienteAdmin, UsuarioAdmin } from '../api/auth';
import { userMessage } from '../api/client';
import { GoogleLoginSection } from '../components/admin/GoogleLoginSection';
import { Button } from '../components/ui/Button';
import { useCodeGate } from '../components/ui/CodeGate';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import { FormField, TextInput } from '../components/ui/FormField';
import { PageHeader, ResourceView } from '../components/ui/PageParts';
import { SidePanel } from '../components/ui/SidePanel';
import { useToast } from '../components/ui/Toast';
import { AVISO_BORRAR_CLIENTE, AVISO_CREAR_CLIENTE } from '../legal/avisos';
import { cn, formatDateTime } from '../lib/format';

type Pending =
  | { kind: 'suspender'; client: ClienteAdmin }
  | { kind: 'borrar'; client: ClienteAdmin }
  | { kind: 'quitar'; user: UsuarioAdmin };

/** Cliente de la plataforma (Perchas): no se puede borrar desde aquí. */
const PLATFORM_CLIENT_ID = 1;
const NEW_CLIENT_FORM = 'form-nuevo-negocio';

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

type Tone = 'ok' | 'off' | 'info';
const TONE_ICON: Record<Tone, LucideIcon> = { ok: CircleCheck, off: CirclePause, info: Hourglass };

/** Chip de estado: icono + palabra, nunca solo color. */
function Chip({ tone, children }: { tone: Tone; children: string }) {
  const Icon = TONE_ICON[tone];
  return (
    <span
      className={cn(
        'inline-flex h-7 items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 text-chip font-semibold',
        tone === 'ok' && 'border-[color-mix(in_srgb,var(--sem-exito-fg)_30%,transparent)] bg-sem-exito-bg text-sem-exito-fg',
        tone === 'off' && 'border-[color-mix(in_srgb,var(--sem-error-fg)_30%,transparent)] bg-sem-error-bg text-sem-error-fg',
        tone === 'info' && 'border-[color-mix(in_srgb,var(--sem-aviso-fg)_30%,transparent)] bg-sem-aviso-bg text-sem-aviso-fg',
      )}
    >
      <Icon size={14} aria-hidden="true" />
      {children}
    </span>
  );
}

/** Estado de un negocio en una sola palabra. */
function clientStatus(client: ClienteAdmin): { tone: Tone; label: string } {
  if (client.estado === 'suspendido') return { tone: 'off', label: 'Suspendido' };
  if (!client.operativo) return { tone: 'info', label: 'En preparación' };
  return { tone: 'ok', label: 'Activo' };
}

const RELATIVE = new Intl.RelativeTimeFormat('es-CO', { numeric: 'auto' });

/** «hace 2 horas», «ayer»… (con la fecha exacta en `title`). */
function relativeTime(iso: string): string {
  const diff = (new Date(iso).getTime() - Date.now()) / 1000;
  if (Number.isNaN(diff)) return 'Sin fecha';
  const abs = Math.abs(diff);
  if (abs < 60) return 'hace un momento';
  if (abs < 3600) return RELATIVE.format(Math.round(diff / 60), 'minute');
  if (abs < 86400) return RELATIVE.format(Math.round(diff / 3600), 'hour');
  if (abs < 86400 * 30) return RELATIVE.format(Math.round(diff / 86400), 'day');
  return formatDateTime(iso);
}

function lastAccess(client: ClienteAdmin): string | null {
  const dates = client.usuarios.map((u) => u.ultimo_acceso).filter((d): d is string => !!d);
  if (dates.length === 0) return null;
  return dates.reduce((a, b) => (new Date(a) > new Date(b) ? a : b));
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
      <div className="flex min-w-0 items-center gap-3">
        <span
          aria-hidden="true"
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-surface-3 text-chip font-semibold text-ink-2"
        >
          {(user.nombre || user.correo).trim().charAt(0).toUpperCase()}
        </span>
        <div className="min-w-0">
          <p className="truncate font-semibold text-ink">{user.nombre || user.correo}</p>
          {user.nombre ? <p className="truncate text-small text-ink-2">{user.correo}</p> : null}
          <p className="text-small text-ink-muted">
            {user.ultimo_acceso ? `Último acceso: ${formatDateTime(user.ultimo_acceso)}` : 'Aún no ha entrado'}
          </p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-1">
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
      <Button
        type="submit"
        variant="secondary"
        loading={saving}
        loadingLabel="Agregando…"
        icon={<UserPlus size={18} aria-hidden="true" />}
      >
        Dar acceso
      </Button>
    </form>
  );
}

/** Columnas de la tabla de negocios (escritorio). */
const COLS = 'xl:grid xl:grid-cols-[minmax(0,1fr)_9rem_9.5rem_7.5rem_26rem] xl:items-center xl:gap-4';

function TableHead() {
  return (
    <div aria-hidden="true" className={cn('hidden h-9 border-b border-line bg-surface-2 px-4 xl:grid', COLS)}>
      {['Negocio', 'Estado', 'Personas', 'Último acceso', 'Acciones'].map((h, i) => (
        <span key={h} className={cn('eyebrow', i === 4 && 'text-right')}>
          {h}
        </span>
      ))}
    </div>
  );
}

function ClientRow({
  client,
  open,
  flash,
  onToggleOpen,
  actions,
  children,
}: {
  client: ClienteAdmin;
  open: boolean;
  flash: boolean;
  onToggleOpen: () => void;
  actions: ReactNode;
  children: ReactNode;
}) {
  const panelId = useId();
  const status = clientStatus(client);
  const withAccess = client.usuarios.filter((u) => u.activo).length;
  const first = client.usuarios[0]?.correo;
  const last = lastAccess(client);
  return (
    <li className={cn('border-t border-line first:border-t-0', flash && 'row-flash')}>
      <div className={cn('flex flex-col gap-3 px-4 py-3 xl:min-h-[3.5rem] xl:py-2', COLS)}>
        <div className="flex min-w-0 items-center gap-3">
          <span
            aria-hidden="true"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-surface-3 text-small font-semibold text-ink"
          >
            {client.nombre.trim().charAt(0).toUpperCase()}
          </span>
          <div className="min-w-0 flex-1">
            <h2 id={`cliente-${client.id}`} className="text-base font-semibold leading-6 text-ink">
              <button
                type="button"
                aria-expanded={open}
                aria-controls={panelId}
                onClick={onToggleOpen}
                className="group -mx-1 inline-flex max-w-full items-center gap-1 rounded-sm px-1 text-left hover:text-brand-fg"
              >
                <span className="truncate" title={client.nombre}>{client.nombre}</span>
                <ChevronRight
                  size={16}
                  aria-hidden="true"
                  className={cn('shrink-0 text-ink-muted transition-transform duration-fast ease-out', open && 'rotate-90')}
                />
              </button>
            </h2>
            <p className="num text-chip text-ink-muted">n.º {client.id}</p>
          </div>
        </div>
        <div className="max-xl:pl-11">
          <Chip tone={status.tone}>{status.label}</Chip>
        </div>
        <div className="min-w-0 text-small text-ink-2 max-xl:flex max-xl:flex-wrap max-xl:gap-x-2 max-xl:pl-11">
          <p className="num">{withAccess === 1 ? '1 con acceso' : `${withAccess} con acceso`}</p>
          {first ? <p className="truncate text-ink-muted">{first}</p> : null}
        </div>
        <p className="num text-small text-ink-2 max-xl:pl-11" title={last ? formatDateTime(last) : undefined}>
          <span className="xl:hidden">Último acceso: </span>
          {last ? relativeTime(last) : 'Nunca'}
        </p>
        <div className="flex flex-wrap gap-2 max-xl:pl-11 xl:flex-nowrap xl:justify-end xl:[&_button]:whitespace-nowrap">{actions}</div>
      </div>
      {open ? (
        <div id={panelId} className="border-t border-line bg-surface-2 px-4 pb-5 pt-4 xl:pl-[3.75rem]">
          {children}
        </div>
      ) : null}
    </li>
  );
}

/**
 * Negocios de la plataforma (vista exclusiva del administrador, dentro de AdminShell;
 * docs/DISENO-REDXORIA.md 8.3). Cada negocio tiene sus correos autorizados, que entran con
 * «Continuar con Google». «Entrar como administrador» abre su panel en modo «Viendo como».
 * «Nuevo negocio» abre un panel lateral con el formulario.
 */
export default function Negocios() {
  const query = useClients();
  const session = useSession();
  const setActive = useSetActiveClient();
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const gate = useCodeGate();
  const [creatingOpen, setCreatingOpen] = useState(false);
  const [nuevo, setNuevo] = useState('');
  const [nuevoError, setNuevoError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const [motivo, setMotivo] = useState('');
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState<Record<number, boolean>>({});
  const [flashId, setFlashId] = useState<number | null>(null);
  const activeId = session.data?.cliente_activo?.id ?? null;
  const dialog = dialogText(pending);
  const motivoSupported = supportsSuspensionReason(query.data);
  const motivoId = useId();

  useEffect(() => {
    if (flashId === null) return;
    const t = window.setTimeout(() => setFlashId(null), 2000);
    return () => window.clearTimeout(t);
  }, [flashId]);

  useEffect(() => {
    if (pending?.kind !== 'suspender') setMotivo('');
  }, [pending]);

  const refresh = () => qc.invalidateQueries({ queryKey: CLIENTS_KEY });
  const fail = (err: unknown) => toast.push({ tone: 'error', title: 'No se pudo', message: userMessage(err) });

  // Por omisión se despliegan los negocios sin nadie con acceso: lo siguiente es darles acceso.
  const isOpen = (client: ClienteAdmin) => expanded[client.id] ?? client.usuarios.length === 0;

  const closeCreate = () => {
    setCreatingOpen(false);
    setNuevoError(null);
  };

  const createClient = async (e: FormEvent) => {
    e.preventDefault();
    if (!nuevo.trim()) {
      setNuevoError('Escriba el nombre del cliente.');
      return;
    }
    setNuevoError(null);
    setCreating(true);
    try {
      const created = await adminApi.createClient(nuevo.trim());
      setNuevo('');
      setCreatingOpen(false);
      toast.push({ tone: 'exito', title: 'Cliente creado', message: 'Ahora dele acceso a sus correos.' });
      if (created && typeof created.id === 'number') {
        setFlashId(created.id);
        setExpanded((cur) => ({ ...cur, [created.id]: true }));
      }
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
      onSuccess: () => {
        markViewingAs(client.id);
        navigate('/');
      },
      onError: fail,
    });
  };

  const confirmPending = async () => {
    if (!pending) return;
    setBusy(true);
    try {
      if (pending.kind === 'suspender') {
        // El motivo solo viaja si el programa ya lo guarda (si no, se enviaría y se perdería).
        await adminApi.setClientState(pending.client.id, 'suspendido', motivoSupported ? motivo : undefined);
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

  const newButton = (
    <Button icon={<Plus size={18} aria-hidden="true" />} onClick={() => setCreatingOpen(true)}>
      Nuevo negocio
    </Button>
  );

  return (
    <>
      <PageHeader
        eyebrow="Administración"
        title="Negocios"
        description="Cada negocio tiene sus propios datos, conexiones y personas con acceso. Sus personas entran con «Continuar con Google» usando el correo que usted registre aquí."
        actions={newButton}
      />

      <ResourceView
        query={query}
        endpoint="/api/admin/clientes"
        notConnected={{ title: 'Falta actualizar el programa', description: 'Esta versión del programa no administra clientes.' }}
        empty={{
          title: 'Aún no hay *negocios*',
          description: 'Cree el primero y luego dele acceso a los correos de sus personas.',
          motif: 'negocios',
          action: newButton,
        }}
        isEmpty={(d) => d.clientes.length === 0 && d.administradores.length === 0}
      >
        {(data) => (
          <div className="space-y-10">
            <section aria-label="Lista de negocios" className="overflow-hidden rounded-lg border border-line bg-surface shadow-card">
              <TableHead />
              {data.clientes.length === 0 ? (
                <p className="px-4 py-8 text-center text-base text-ink-2">Todavía no hay negocios. Use «Nuevo negocio».</p>
              ) : (
                <ul>
                  {data.clientes.map((client) => {
                    const suspended = client.estado === 'suspendido';
                    const actions = suspended ? (
                      <>
                        {client.id !== PLATFORM_CLIENT_ID && (
                          <Button
                            variant="tertiary"
                            className="px-3"
                            icon={<Trash2 size={16} aria-hidden="true" />}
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
                        <Button variant="tertiary" className="px-3" onClick={() => setPending({ kind: 'suspender', client })}>
                          Suspender acceso
                        </Button>
                        <Button
                          icon={<LogIn size={16} aria-hidden="true" />}
                          loading={setActive.isPending && setActive.variables === client.id}
                          loadingLabel="Entrando…"
                          aria-label={`Entrar como administrador a ${client.nombre}`}
                          onClick={() => enter(client)}
                        >
                          Entrar como administrador
                        </Button>
                      </>
                    );
                    return (
                      <ClientRow
                        key={client.id}
                        client={client}
                        open={isOpen(client)}
                        flash={flashId === client.id}
                        onToggleOpen={() => setExpanded((cur) => ({ ...cur, [client.id]: !isOpen(client) }))}
                        actions={actions}
                      >
                        <h3 className="eyebrow">Personas con acceso</h3>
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
                      </ClientRow>
                    );
                  })}
                </ul>
              )}
            </section>

            <section aria-labelledby="admins-titulo">
              <div className="flex items-start gap-3">
                <span className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-line bg-surface text-brand">
                  <ShieldCheck size={18} aria-hidden="true" />
                </span>
                <div>
                  <h2 id="admins-titulo" className="text-h2 font-semibold text-ink">
                    Administradores de la plataforma
                  </h2>
                  <p className="mt-1 max-w-prose text-base text-ink-2">
                    Ven a todos los clientes y manejan conexiones, claves, modo real y respaldos. Agregar o quitar uno pide el
                    código de confirmación. Active la verificación en 2 pasos en su cuenta de Google.
                  </p>
                </div>
              </div>
              <div className="mt-4 rounded-lg border border-line bg-surface px-4 pb-4 shadow-card">
                {data.administradores.length === 0 ? (
                  <p className="pt-4 text-base text-ink-2">
                    No hay administradores con Google. Créelo con scripts\Crear-Administrador.ps1.
                  </p>
                ) : (
                  <ul className="divide-y divide-line">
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
              </div>
            </section>
          </div>
        )}
      </ResourceView>

      {/* Fuera de la lista: en el primer arranque (acceso de emergencia) debe verse aunque la lista falle. */}
      <div className="mt-10">
        <GoogleLoginSection />
      </div>

      <SidePanel
        open={creatingOpen}
        eyebrow="Administración"
        title="Nuevo negocio"
        description="Tendrá sus propios datos, conexiones, claves y respaldos."
        onClose={closeCreate}
        footer={
          <>
            <Button variant="secondary" onClick={closeCreate} disabled={creating}>
              Cancelar
            </Button>
            <Button
              type="submit"
              form={NEW_CLIENT_FORM}
              loading={creating}
              loadingLabel="Creando…"
              icon={<Plus size={18} aria-hidden="true" />}
            >
              Crear cliente
            </Button>
          </>
        }
      >
        <form id={NEW_CLIENT_FORM} onSubmit={(e) => void createClient(e)} aria-label="Crear cliente" className="space-y-5">
          <FormField
            label="Nombre del negocio"
            hint="Cada cliente tiene sus propios datos, conexiones, claves y respaldos. Después entre a su panel y conecte sus cuentas."
            error={nuevoError}
          >
            {(p) => <TextInput {...p} value={nuevo} onChange={(e) => setNuevo(e.target.value)} maxLength={120} />}
          </FormField>
          <p className="note text-small">{AVISO_CREAR_CLIENTE}</p>
        </form>
      </SidePanel>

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
      >
        {pending?.kind === 'suspender' && motivoSupported ? (
          <div className="space-y-1">
            <label htmlFor={motivoId} className="block text-small font-semibold text-ink-2">
              Motivo (lo verá la persona)
            </label>
            <textarea
              id={motivoId}
              rows={3}
              maxLength={MOTIVO_MAX}
              value={motivo}
              onChange={(e) => setMotivo(e.target.value)}
              aria-describedby={`${motivoId}-cuenta`}
              className="field-control resize-y py-2.5"
            />
            <p id={`${motivoId}-cuenta`} className="num text-right text-chip text-ink-muted">
              {motivo.length}/{MOTIVO_MAX} · opcional
            </p>
          </div>
        ) : null}
      </ConfirmDialog>
      {gate.dialog}
    </>
  );
}
