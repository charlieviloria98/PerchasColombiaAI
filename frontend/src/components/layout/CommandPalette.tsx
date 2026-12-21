import { useEffect, useId, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent as ReactKeyboardEvent } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import { Building2, ClipboardCheck, CornerDownLeft, LogOut, Palette, Search, SquarePen } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { isAdmin, logout, useClients, useSession, useSetActiveClient } from '../../api/auth';
import { cn } from '../../lib/format';
import { useFocusTrap } from '../../lib/hooks';
import { nextTheme, readStoredTheme, setTheme, THEME_LABELS } from '../../lib/theme';
import { navGroupsFor } from './nav';

interface Command {
  id: string;
  group: 'Ir a' | 'Acciones' | 'Negocios';
  label: string;
  hint?: string;
  icon: LucideIcon;
  run: () => void;
}

/** Sin tildes ni mayúsculas: «analitica» encuentra «Analítica». */
function normalize(text: string): string {
  return text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
}

/** Atajo global Cmd/Ctrl+K para abrir o cerrar la paleta. */
export function useCommandShortcut(onToggle: () => void): void {
  const ref = useRef(onToggle);
  ref.current = onToggle;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        ref.current();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);
}

/**
 * Paleta de comandos (docs/DISENO-REDXORIA.md 6.7): Cmd/Ctrl+K o el botón «Buscar».
 * Patrón ARIA combobox + listbox; flechas, Inicio/Fin, Enter y Esc. Sin dependencias nuevas.
 */
export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  if (!open) return null;
  return createPortal(<PaletteBody onClose={onClose} />, document.body);
}

function PaletteBody({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const session = useSession();
  const admin = isAdmin(session.data, session.error);
  const strictAdmin = session.data?.usuario.rol === 'admin';
  const clients = useClients(strictAdmin);
  const setActive = useSetActiveClient();
  const [query, setQuery] = useState('');
  const [active, setActiveIndex] = useState(0);
  const ref = useRef<HTMLDivElement>(null);
  const listId = useId();
  const optionId = (i: number) => `${listId}-op-${i}`;

  useFocusTrap(ref, true, onClose, 'input');

  const commands = useMemo<Command[]>(() => {
    const go = (path: string) => () => {
      onClose();
      navigate(path);
    };
    const nav: Command[] = navGroupsFor(admin).flatMap((g) =>
      g.items.map((i) => ({ id: `nav-${i.path}`, group: 'Ir a' as const, label: i.label, hint: g.label, icon: i.icon, run: go(i.path) })),
    );
    const actions: Command[] = [
      { id: 'a-aprobar', group: 'Acciones', label: 'Aprobar publicaciones', icon: ClipboardCheck, run: go('/aprobaciones') },
      { id: 'a-publicar', group: 'Acciones', label: 'Nueva publicación manual', icon: SquarePen, run: go('/publicar') },
      {
        id: 'a-tema',
        group: 'Acciones',
        label: 'Cambiar tema',
        hint: `Ahora: ${THEME_LABELS[readStoredTheme()]}`,
        icon: Palette,
        run: () => {
          setTheme(nextTheme(readStoredTheme()));
          onClose();
        },
      },
    ];
    if (session.data) {
      actions.push({
        id: 'a-salir',
        group: 'Acciones',
        label: 'Cerrar sesión',
        icon: LogOut,
        run: () => {
          onClose();
          void logout();
        },
      });
    }
    const negocios: Command[] = strictAdmin
      ? [
          { id: 'n-panel', group: 'Negocios', label: 'Panel de negocios', icon: Building2, run: go('/clientes') },
          ...(clients.data?.clientes ?? [])
            .filter((c) => c.estado === 'activo')
            .map((c) => ({
              id: `n-${c.id}`,
              group: 'Negocios' as const,
              label: `Entrar a ${c.nombre}`,
              icon: Building2,
              run: () => {
                onClose();
                setActive.mutate(c.id, { onSuccess: () => navigate('/') });
              },
            })),
        ]
      : [];
    return [...nav, ...actions, ...negocios];
  }, [admin, strictAdmin, clients.data, session.data, navigate, onClose, setActive]);

  const q = normalize(query);
  const results = q ? commands.filter((c) => normalize(`${c.label} ${c.hint ?? ''}`).includes(q)) : commands;
  const groups = (['Ir a', 'Acciones', 'Negocios'] as const)
    .map((g) => ({ label: g, items: results.filter((c) => c.group === g) }))
    .filter((g) => g.items.length > 0);
  const flat = groups.flatMap((g) => g.items);
  const current = Math.min(active, Math.max(flat.length - 1, 0));

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  const activeId = flat.length > 0 ? optionId(current) : undefined;
  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView?.({ block: 'nearest' });
  }, [activeId]);

  const onKey = (e: ReactKeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((current + 1) % Math.max(flat.length, 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((current - 1 + flat.length) % Math.max(flat.length, 1));
    } else if (e.key === 'Home' && e.ctrlKey) {
      e.preventDefault();
      setActiveIndex(0);
    } else if (e.key === 'End' && e.ctrlKey) {
      e.preventDefault();
      setActiveIndex(flat.length - 1);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      flat[current]?.run();
    }
  };

  let index = -1;
  return (
    <div className="fixed inset-0 z-[65] flex items-start justify-center px-2 pt-2 sm:px-4 sm:pt-[12vh]">
      <div className="scrim-in absolute inset-0 bg-[var(--scrim)]" aria-hidden="true" onClick={onClose} />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label="Buscar en REDXORIA"
        className="dialog-in relative flex max-h-[min(560px,calc(100dvh-1rem))] w-full max-w-[560px] flex-col overflow-hidden rounded-xl border border-line bg-[color-mix(in_srgb,var(--color-surface)_92%,transparent)] shadow-modal backdrop-blur-lg"
      >
        <div className="flex h-13 shrink-0 items-center gap-3 border-b border-line px-4">
          <Search size={18} aria-hidden="true" className="shrink-0 text-ink-muted" />
          <input
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={activeId}
            aria-label="Buscar pantallas y acciones"
            placeholder="Buscar pantallas y acciones…"
            autoComplete="off"
            spellCheck={false}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={onKey}
            className="h-full min-w-0 flex-1 bg-transparent text-base text-ink outline-none placeholder:text-ink-muted"
          />
          <kbd className="hidden rounded-sm border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-chip text-ink-2 sm:inline-block">
            Esc
          </kbd>
          <button
            type="button"
            onClick={onClose}
            className="min-h-touch rounded-md px-2 text-small font-semibold text-ink-2 hover:text-ink sm:hidden"
          >
            Cerrar
          </button>
        </div>

        <ul id={listId} role="listbox" aria-label="Resultados" className="min-h-0 flex-1 overflow-y-auto p-1.5">
          {flat.length === 0 ? (
            <li role="presentation" className="px-3 py-10 text-center text-base text-ink-2">
              Sin resultados para «{query}»
            </li>
          ) : (
            groups.map((g) => (
              <li key={g.label} role="presentation">
                <p className="eyebrow px-3 pb-1 pt-3" aria-hidden="true">
                  {g.label}
                </p>
                <ul role="group" aria-label={g.label}>
                  {g.items.map((c) => {
                    index += 1;
                    const i = index;
                    const selected = i === current;
                    const Icon = c.icon;
                    return (
                      <li
                        key={c.id}
                        id={optionId(i)}
                        role="option"
                        aria-selected={selected}
                        onMouseMove={() => setActiveIndex(i)}
                        onClick={() => c.run()}
                        className={cn(
                          'flex min-h-touch cursor-pointer items-center gap-3 rounded-md px-3 text-base',
                          selected ? 'bg-overlay-selected text-ink' : 'text-ink-2',
                        )}
                      >
                        <Icon size={18} aria-hidden="true" className={cn('shrink-0', selected ? 'text-brand' : 'text-ink-muted')} />
                        <span className="min-w-0 flex-1 truncate">{c.label}</span>
                        {c.hint ? <span className="hidden text-small text-ink-muted sm:inline">{c.hint}</span> : null}
                        {selected ? <CornerDownLeft size={16} aria-hidden="true" className="shrink-0 text-ink-muted" /> : null}
                      </li>
                    );
                  })}
                </ul>
              </li>
            ))
          )}
        </ul>

        <div className="hidden shrink-0 items-center gap-4 border-t border-line px-4 py-2 text-chip text-ink-muted sm:flex" aria-hidden="true">
          <span>
            <kbd className="font-mono">↑↓</kbd> moverse
          </span>
          <span>
            <kbd className="font-mono">Enter</kbd> abrir
          </span>
          <span>
            <kbd className="font-mono">Esc</kbd> cerrar
          </span>
        </div>
      </div>
    </div>
  );
}
