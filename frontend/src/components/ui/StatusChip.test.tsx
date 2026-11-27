import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { PUBLICATION_STATUSES } from '../../api/types';
import { StatusChip, statusText } from './StatusChip';

describe('StatusChip', () => {
  it.each(PUBLICATION_STATUSES)('muestra icono + texto para "%s"', (status) => {
    const { container } = render(<StatusChip status={status} />);
    expect(screen.getByText(statusText(status))).toBeInTheDocument();
    const icon = container.querySelector('svg');
    expect(icon).not.toBeNull();
    expect(icon).toHaveAttribute('aria-hidden', 'true');
    expect(container.firstElementChild).toHaveAttribute('title');
  });

  it('cubre exactamente los 8 estados del diseño (incluye "Por aprobar", ADR-021)', () => {
    expect(PUBLICATION_STATUSES).toHaveLength(8);
    expect(statusText('pendiente_aprobacion')).toBe('Por aprobar');
  });

  it('Omitido lleva borde discontinuo; los demás no', () => {
    const { container, rerender } = render(<StatusChip status="omitido" />);
    expect(container.firstElementChild?.className).toContain('border-dashed');
    rerender(<StatusChip status="publicado" />);
    expect(container.firstElementChild?.className).not.toContain('border-dashed');
  });

  it('Procesando anima el icono solo con la clase que respeta prefers-reduced-motion', () => {
    const { container } = render(<StatusChip status="procesando" />);
    expect(container.querySelector('svg')?.getAttribute('class')).toContain('spin-motion');
  });

  it('un destino asistido (external_id asistido-) dice «Listo para publicar a mano» y no «Publicado»', () => {
    render(<StatusChip status="publicado" externalId="asistido-123" />);
    expect(screen.getByText('Listo para publicar a mano')).toBeInTheDocument();
    expect(screen.queryByText('Publicado')).toBeNull();
  });
});
