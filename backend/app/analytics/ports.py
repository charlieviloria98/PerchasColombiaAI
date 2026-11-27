"""Puerto de lectura de métricas (la implementación real con Composio la hace la Fase 8)."""

from __future__ import annotations

from typing import Protocol

from app.analytics.domain import MetricsReading, PostRef


class MetricsSource(Protocol):
    """Lee las métricas de UNA publicación ya hecha.

    Reglas del contrato: devuelve ``None`` en los valores que la red no entrega (nunca ceros
    inventados); lanza ``MetricsUnavailableError`` si no hay lectura; sus mensajes no incluyen
    secretos; solo recibe la referencia (sin textos ni datos de clientes).
    """

    @property
    def is_simulated(self) -> bool: ...

    def fetch(self, post_ref: PostRef) -> MetricsReading: ...
