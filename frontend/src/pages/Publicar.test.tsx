import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ok, stubApi } from '../test/api-stub';
import { renderWithProviders } from '../test/utils';
import Publicar from './Publicar';

afterEach(() => vi.unstubAllGlobals());

const FILES = {
  items: [
    { id: 'drv-1', nombre: 'percha-madera.jpg', tipo: 'imagen', ruta: 'Perchas/Madera', miniatura_url: '/api/drive/files/drv-1/thumbnail' },
    { id: 'drv-2', nombre: 'sin-miniatura.jpg', tipo: 'imagen', ruta: 'Perchas', miniatura_url: null },
  ],
  total: 2,
  page: 1,
  page_size: 100,
};

describe('Publicación manual: vista previa', () => {
  it('muestra la miniatura del archivo elegido y el texto debajo', async () => {
    stubApi({ 'GET /api/drive/files': ok(FILES), 'GET /api/settings': ok({ modo_real: false }) });
    renderWithProviders(<Publicar />);
    const user = userEvent.setup();
    expect(screen.queryByRole('img', { name: /Vista previa de/ })).not.toBeInTheDocument();
    const select = await screen.findByLabelText('Archivo de Drive');
    await screen.findByRole('option', { name: 'percha-madera.jpg' });
    await user.selectOptions(select, 'drv-1');
    const img = await screen.findByRole('img', { name: 'Vista previa de percha-madera.jpg' });
    expect(img).toHaveAttribute('src', '/api/drive/files/drv-1/thumbnail');
    await user.type(screen.getByLabelText(/Texto de la publicación/), 'Perchas nuevas');
    expect(screen.getByText('Perchas nuevas', { selector: 'p' })).toBeInTheDocument();
  });

  it('si la miniatura no carga, avisa sin romper el formulario', async () => {
    stubApi({ 'GET /api/drive/files': ok(FILES), 'GET /api/settings': ok({ modo_real: false }) });
    renderWithProviders(<Publicar />);
    const user = userEvent.setup();
    const select = await screen.findByLabelText('Archivo de Drive');
    await screen.findByRole('option', { name: 'percha-madera.jpg' });
    await user.selectOptions(select, 'drv-1');
    fireEvent.error(await screen.findByRole('img', { name: 'Vista previa de percha-madera.jpg' }));
    expect(await screen.findByText(/No se pudo cargar la vista previa/)).toBeInTheDocument();
  });

  it('sin miniatura se ve el marco con el texto, como antes', async () => {
    stubApi({ 'GET /api/drive/files': ok(FILES), 'GET /api/settings': ok({ modo_real: false }) });
    renderWithProviders(<Publicar />);
    const user = userEvent.setup();
    const select = await screen.findByLabelText('Archivo de Drive');
    await screen.findByRole('option', { name: 'sin-miniatura.jpg' });
    await user.selectOptions(select, 'drv-2');
    expect(screen.queryByRole('img', { name: /Vista previa de/ })).not.toBeInTheDocument();
    expect(screen.getByText('El texto de la publicación aparecerá aquí.')).toBeInTheDocument();
  });
});
