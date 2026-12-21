import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import type { Sesion } from '../../api/auth';
import { ok, stubApi } from '../../test/api-stub';
import { renderWithProviders } from '../../test/utils';
import { CommandPalette, useCommandShortcut } from './CommandPalette';

afterEach(() => vi.unstubAllGlobals());

const SESION: Sesion = {
  usuario: { correo: 'ana@gmail.com', nombre: 'Ana', rol: 'cliente' },
  emergencia: false,
  cliente_activo: { id: 2, nombre: 'Tienda Dos', estado: 'activo', operativo: true },
};

function Harness() {
  const [open, setOpen] = useState(false);
  useCommandShortcut(() => setOpen((v) => !v));
  return (
    <>
      <Routes>
        <Route path="/" element={<h1>Inicio</h1>} />
        <Route path="/calendario" element={<h1>Calendario de prueba</h1>} />
        <Route path="/analitica" element={<h1>Analítica de prueba</h1>} />
      </Routes>
      <CommandPalette open={open} onClose={() => setOpen(false)} />
    </>
  );
}

describe('Paleta de comandos', () => {
  it('abre con Ctrl+K, filtra sin tildes, navega con flechas y Enter', async () => {
    const user = userEvent.setup();
    stubApi({ 'GET /api/auth/me': ok(SESION) });
    renderWithProviders(<Harness />);
    await user.keyboard('{Control>}k{/Control}');
    const dialog = await screen.findByRole('dialog', { name: 'Buscar en REDXORIA' });
    const input = screen.getByRole('combobox', { name: 'Buscar pantallas y acciones' });
    expect(dialog.contains(document.activeElement)).toBe(true);
    expect(input).toHaveFocus();

    await user.type(input, 'analitica');
    const options = screen.getAllByRole('option');
    expect(options[0]).toHaveTextContent('Analítica');
    expect(options[0]).toHaveAttribute('aria-selected', 'true');
    await user.keyboard('{Enter}');
    expect(await screen.findByRole('heading', { name: 'Analítica de prueba' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'Buscar en REDXORIA' })).toBeNull();
  });

  it('las flechas mueven la opción activa y Esc cierra', async () => {
    const user = userEvent.setup();
    stubApi({ 'GET /api/auth/me': ok(SESION) });
    renderWithProviders(<Harness />);
    await user.keyboard('{Control>}k{/Control}');
    const input = await screen.findByRole('combobox', { name: 'Buscar pantallas y acciones' });
    const first = screen.getAllByRole('option')[0]!;
    expect(input).toHaveAttribute('aria-activedescendant', first.id);
    await user.keyboard('{ArrowDown}');
    const second = screen.getAllByRole('option')[1]!;
    expect(second).toHaveAttribute('aria-selected', 'true');
    expect(input).toHaveAttribute('aria-activedescendant', second.id);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Buscar en REDXORIA' })).toBeNull();
  });

  it('una persona cliente no ve el grupo «Negocios» y sin coincidencias lo dice', async () => {
    const user = userEvent.setup();
    stubApi({ 'GET /api/auth/me': ok(SESION) });
    renderWithProviders(<Harness />);
    await user.keyboard('{Control>}k{/Control}');
    const input = await screen.findByRole('combobox', { name: 'Buscar pantallas y acciones' });
    expect(screen.queryByRole('group', { name: 'Negocios' })).toBeNull();
    await user.type(input, 'zzzz');
    expect(screen.getByText('Sin resultados para «zzzz»')).toBeInTheDocument();
  });
});
