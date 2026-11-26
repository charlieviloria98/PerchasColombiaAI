import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ConfirmDialog } from './ConfirmDialog';

function setup(props: Partial<Parameters<typeof ConfirmDialog>[0]> = {}) {
  const onConfirm = vi.fn();
  const onCancel = vi.fn();
  render(
    <ConfirmDialog
      open
      title="¿Restaurar este respaldo?"
      description="Va a reemplazar los datos actuales."
      keeps="Las credenciales no se restauran."
      confirmLabel="Restaurar respaldo"
      requireText="RESTAURAR"
      onConfirm={onConfirm}
      onCancel={onCancel}
      {...props}
    />,
  );
  return { onConfirm, onCancel };
}

describe('ConfirmDialog', () => {
  it('es un alertdialog modal con título y descripción enlazados', () => {
    setup();
    const dlg = screen.getByRole('alertdialog');
    expect(dlg).toHaveAttribute('aria-modal', 'true');
    expect(dlg).toHaveAccessibleName('¿Restaurar este respaldo?');
    expect(dlg).toHaveAccessibleDescription(/reemplazar los datos actuales/);
  });

  it('el foco inicial queda en "Cancelar"', () => {
    setup();
    expect(screen.getByRole('button', { name: 'Cancelar' })).toHaveFocus();
  });

  it('el botón peligroso exige escribir RESTAURAR', async () => {
    const user = userEvent.setup();
    const { onConfirm } = setup();
    const confirm = screen.getByRole('button', { name: 'Restaurar respaldo' });
    expect(confirm).toBeDisabled();

    await user.type(screen.getByLabelText(/escriba RESTAURAR/i), 'restaurar');
    expect(confirm).toBeDisabled();

    await user.clear(screen.getByLabelText(/escriba RESTAURAR/i));
    await user.type(screen.getByLabelText(/escriba RESTAURAR/i), 'RESTAURAR');
    expect(confirm).toBeEnabled();
    await user.click(confirm);
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it('Esc cierra (onCancel)', async () => {
    const user = userEvent.setup();
    const { onCancel } = setup();
    await user.keyboard('{Escape}');
    expect(onCancel).toHaveBeenCalled();
  });

  it('sin requireText el botón está activo desde el inicio', () => {
    setup({ requireText: undefined, tone: 'primary', confirmLabel: 'Reanudar' });
    expect(screen.getByRole('button', { name: 'Reanudar' })).toBeEnabled();
    expect(screen.queryByLabelText(/escriba/i)).toBeNull();
  });

  it('atrapa el foco: Tab desde el último botón vuelve al primero', async () => {
    const user = userEvent.setup();
    setup({ requireText: undefined, confirmLabel: 'Pausar todo' });
    await user.tab();
    expect(screen.getByRole('button', { name: 'Pausar todo' })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole('button', { name: 'Cancelar' })).toHaveFocus();
  });
});
