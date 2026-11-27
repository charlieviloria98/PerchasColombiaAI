import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AutomationToggle } from '../components/layout/AutomationToggle';
import { fail, ok, stubApi } from '../test/api-stub';
import { renderWithProviders } from '../test/utils';
import Horarios from './Horarios';
import Prioridades from './Prioridades';

afterEach(() => vi.unstubAllGlobals());

const NEEDS_CODE = fail(428, 'confirmacion_requerida', 'El código de confirmación falta, venció o no es correcto.');

describe('Acciones críticas con código (F7-04)', () => {
  it('pausar envía confirmacion:true (el backend lo exige)', async () => {
    const calls = stubApi({
      'GET /api/automation': ok({ activa: true, motor: 'funcionando', en_cola: 0, vencidas: 0 }),
      'POST /api/automation/pause': ok({ activa: false, motor: 'detenido', en_cola: 0, vencidas: 0 }),
    });
    renderWithProviders(<AutomationToggle />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Automatización: Activa/ }));
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Pausar todo' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/automation/pause')?.body).toEqual({ confirmacion: true }));
  });

  it('reanudar: si el programa pide código abre el diálogo y reintenta con el código', async () => {
    let attempts = 0;
    const calls = stubApi({
      'GET /api/automation': ok({ activa: false, motor: 'detenido', en_cola: 0, vencidas: 0 }),
      'POST /api/confirmation/request': ok({ expira_en_segundos: 300, donde: 'Lea el código de 4 dígitos en la ventana del lanzador (PowerShell).' }),
      'POST /api/automation/resume': (c) => {
        attempts += 1;
        const body = c.body as { codigo?: string };
        return body.codigo === '1234' ? ok({ activa: true, motor: 'funcionando', en_cola: 0, vencidas: 0 }) : NEEDS_CODE.clone();
      },
    });
    renderWithProviders(<AutomationToggle />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Automatización: En pausa/ }));
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Reanudar' }));
    const dlg = await screen.findByRole('alertdialog', { name: /reanudar la automatización/i });
    await user.click(within(dlg).getByRole('button', { name: 'Pedir código' }));
    await user.type(await within(dlg).findByLabelText('Código de confirmación'), '1234');
    expect(within(dlg).getByText(/ventana del lanzador/)).toBeInTheDocument();
    await user.click(within(dlg).getByRole('button', { name: 'Reanudar' }));
    await waitFor(() => expect(calls.filter((c) => c.path === '/api/automation/resume').pop()?.body).toEqual({ confirmacion: true, codigo: '1234' }));
    expect(attempts).toBe(2);
    await waitFor(() => expect(screen.queryByRole('alertdialog', { name: /reanudar la automatización/i })).not.toBeInTheDocument());
  });

  it('horarios: guarda sin código si el programa no lo pide', async () => {
    const calls = stubApi({
      'GET /api/schedule': ok({ manana: '08:30', tarde: '17:30', zona_horaria: 'America/Bogota' }),
      'PUT /api/schedule': ok({ manana: '09:00', tarde: '17:30', zona_horaria: 'America/Bogota' }),
    });
    renderWithProviders(<Horarios />);
    const user = userEvent.setup();
    const input = await screen.findByLabelText('Franja de la mañana');
    await user.clear(input);
    await user.type(input, '09:00');
    await user.click(screen.getByRole('button', { name: 'Guardar cambios' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ manana: '09:00', tarde: '17:30' }));
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('horarios: con código instalado pide el código y lo envía en el PUT', async () => {
    const calls = stubApi({
      'GET /api/schedule': ok({ manana: '08:30', tarde: '17:30', zona_horaria: 'America/Bogota' }),
      'POST /api/confirmation/request': ok({ expira_en_segundos: 300 }),
      'PUT /api/schedule': (c) => ((c.body as { codigo?: string }).codigo === '9876' ? ok({ manana: '09:00', tarde: '17:30', zona_horaria: 'America/Bogota' }) : NEEDS_CODE.clone()),
    });
    renderWithProviders(<Horarios />);
    const user = userEvent.setup();
    const input = await screen.findByLabelText('Franja de la mañana');
    await user.clear(input);
    await user.type(input, '09:00');
    await user.click(screen.getByRole('button', { name: 'Guardar cambios' }));
    const dlg = await screen.findByRole('alertdialog');
    await user.click(within(dlg).getByRole('button', { name: 'Pedir código' }));
    await user.type(await within(dlg).findByLabelText('Código de confirmación'), '9876');
    await user.click(within(dlg).getByRole('button', { name: 'Guardar horarios' }));
    await waitFor(() => expect(calls.filter((c) => c.method === 'PUT').pop()?.body).toEqual({ manana: '09:00', tarde: '17:30', codigo: '9876' }));
  });
});

describe('Prioridades: reglas del administrador', () => {
  it('lista las reglas protegidas y guarda una nueva con PUT /api/priorities/rules', async () => {
    const calls = stubApi({
      'GET /api/priorities': ok({ items: [], total: 0, page: 1, page_size: 50 }),
      'GET /api/settings': ok({ settings: {} }),
      'GET /api/priorities/rules': ok({ items: [{ nombre: 'Sin ofertas los domingos', accion: 'excluir', categoria: 'ofertas', dias_semana: [6], franja: null, factor: 2 }], total: 1 }),
      'PUT /api/priorities/rules': ok({ nombre: 'x', accion: 'preferir', categoria: 'bordados', factor: 3 }),
    });
    renderWithProviders(<Prioridades />);
    const user = userEvent.setup();
    expect(await screen.findByText('Sin ofertas los domingos')).toBeInTheDocument();
    expect(screen.getByText(/Nunca publicar «ofertas» \(Domingo\)/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Guardar regla' }));
    expect(await screen.findByText(/Póngale un nombre/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Nombre de la regla/), 'Más bordados');
    await user.selectOptions(screen.getByLabelText('Qué hacer'), 'preferir');
    await user.type(screen.getByLabelText('Categoría'), 'bordados');
    await user.click(screen.getByLabelText('Viernes'));
    await user.clear(screen.getByLabelText(/Peso de preferencia/));
    await user.type(screen.getByLabelText(/Peso de preferencia/), '3');
    await user.click(screen.getByRole('button', { name: 'Guardar regla' }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PUT' && c.path === '/api/priorities/rules')?.body).toEqual({
        nombre: 'Más bordados',
        accion: 'preferir',
        categoria: 'bordados',
        dias_semana: [4],
        franja: null,
        factor: 3,
      }),
    );
  });
});
