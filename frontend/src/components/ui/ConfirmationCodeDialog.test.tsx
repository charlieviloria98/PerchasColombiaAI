import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { fail, ok, stubApi } from '../../test/api-stub';
import { ConfirmationCodeDialog } from './ConfirmationCodeDialog';

afterEach(() => vi.unstubAllGlobals());

function setup(onSubmit = vi.fn().mockResolvedValue(undefined), extra: Partial<Parameters<typeof ConfirmationCodeDialog>[0]> = {}) {
  const onClose = vi.fn();
  render(
    <ConfirmationCodeDialog
      open
      accion="desactivar_aprobacion"
      title="¿Desactivar?"
      description="Descripción de prueba"
      warning="Advertencia clara"
      confirmLabel="Desactivar ahora"
      onSubmit={onSubmit}
      onClose={onClose}
      {...extra}
    />,
  );
  return { onSubmit, onClose };
}

describe('ConfirmationCodeDialog', () => {
  it('es un diálogo accesible con título, descripción y foco inicial en Cancelar', () => {
    stubApi({});
    setup();
    const dlg = screen.getByRole('alertdialog', { name: '¿Desactivar?' });
    expect(dlg).toHaveAttribute('aria-modal', 'true');
    expect(dlg).toHaveAccessibleDescription(/Descripción de prueba/);
    expect(screen.getByText('Advertencia clara')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancelar' })).toHaveFocus();
  });

  it('solicita el código, lo recibe escrito y envía la acción con él', async () => {
    const calls = stubApi({ 'POST /api/confirmation/request': ok({ expira_en_segundos: 120 }) });
    const { onSubmit } = setup();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Pedir código' }));
    const input = await screen.findByLabelText('Código de confirmación');
    expect(calls.find((c) => c.path === '/api/confirmation/request')?.body).toEqual({ accion: 'desactivar_aprobacion' });
    const send = screen.getByRole('button', { name: 'Desactivar ahora' });
    expect(send).toBeDisabled();
    await user.type(input, '12a34');
    expect(input).toHaveValue('1234');
    expect(screen.getByText(/Vence en 2:00/)).toBeInTheDocument();
    await user.click(send);
    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith('1234'));
  });

  it('muestra el error en español si el código es incorrecto y deja reintentar', async () => {
    stubApi({ 'POST /api/confirmation/request': ok({ expira_en_segundos: 60 }) });
    const { ApiError } = await import('../../api/client');
    const onSubmit = vi.fn().mockRejectedValue(new ApiError(428, 'codigo_incorrecto', 'x'));
    setup(onSubmit);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Pedir código' }));
    await user.type(await screen.findByLabelText('Código de confirmación'), '0000');
    await user.click(screen.getByRole('button', { name: 'Desactivar ahora' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/código no es correcto/i);
    expect(screen.getByLabelText('Código de confirmación')).toBeInTheDocument();
  });

  it('si el programa aún no entrega códigos (404) lo explica y no permite continuar', async () => {
    stubApi({});
    setup();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Pedir código' }));
    expect(await screen.findByRole('status')).toHaveTextContent(/todavía no entrega códigos/i);
    expect(screen.queryByRole('button', { name: 'Desactivar ahora' })).not.toBeInTheDocument();
  });

  it('con allowWithoutCode permite continuar sin código cuando el servicio no existe', async () => {
    stubApi({ 'POST /api/confirmation/request': fail(404, 'no_encontrado', 'No existe.') });
    const { onSubmit } = setup(undefined, { allowWithoutCode: true });
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Pedir código' }));
    await user.click(await screen.findByRole('button', { name: 'Desactivar ahora' }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith(undefined));
  });

  it('Esc y Cancelar cierran', async () => {
    stubApi({});
    const { onClose } = setup();
    const user = userEvent.setup();
    await user.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
