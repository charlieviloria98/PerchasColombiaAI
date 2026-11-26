import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { resetCsrfForTests } from '../api/client';
import { addDays, todayKey } from '../lib/dates';
import { jsonResponse, mockViewport, renderWithProviders } from '../test/utils';
import Calendario from './Calendario';

beforeEach(() => {
  resetCsrfForTests();
  mockViewport(true);
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(jsonResponse({ items: [], fechas_comerciales: [] }))),
  );
});
afterEach(() => vi.unstubAllGlobals());

const dayButton = (key: string) => document.querySelector<HTMLButtonElement>(`[data-day="${key}"]`);

describe('Calendario: teclado', () => {
  it('las flechas mueven el foco entre días y Esc cierra el día seleccionado', async () => {
    const user = userEvent.setup();
    renderWithProviders(<Calendario />);
    await screen.findByText(/No hay publicaciones programadas en este período/);

    const today = todayKey();
    const start = dayButton(today) as HTMLButtonElement;
    expect(start).toHaveAttribute('tabindex', '0');
    start.focus();

    await user.keyboard('{ArrowRight}');
    expect(dayButton(addDays(today, 1))).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(dayButton(addDays(today, 8))).toHaveFocus();
    await user.keyboard('{ArrowLeft}');
    expect(dayButton(addDays(today, 7))).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(dayButton(today)).toHaveFocus();

    await user.keyboard('{Enter}');
    expect(dayButton(today)).toHaveAttribute('aria-pressed', 'true');
    await user.keyboard('{Escape}');
    expect(dayButton(today)).toHaveAttribute('aria-pressed', 'false');
  });

  it('al salir del mes con las flechas cambia de período y conserva el foco', async () => {
    const user = userEvent.setup();
    renderWithProviders(<Calendario />);
    await screen.findByText(/No hay publicaciones programadas en este período/);
    const today = todayKey();
    (dayButton(today) as HTMLButtonElement).focus();
    for (let i = 0; i < 9; i++) await user.keyboard('{ArrowDown}'); // 63 días
    await screen.findByText(/No hay publicaciones programadas en este período/);
    await vi.waitFor(() => expect(document.activeElement).toHaveAttribute('data-day', addDays(today, 63)));
  });
});
