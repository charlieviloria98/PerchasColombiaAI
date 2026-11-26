"""Puerto del proveedor de texto: el resto de la app no conoce a Claude."""

from __future__ import annotations

from typing import Protocol

from app.ai.models import AnalysisInput, AnalysisResult, CopyContext, CopyResult


class TextProvider(Protocol):
    """Genera textos comerciales y análisis. Sin herramientas: solo devuelve datos."""

    @property
    def is_simulated(self) -> bool:
        """True en el proveedor simulado (se marca SIMULADO en registros y panel)."""
        ...

    def generate_copy(self, context: CopyContext) -> CopyResult:
        """Variantes por plataforma (texto, CTA, hashtags). Lanza ``AIError`` si falla."""
        ...

    def analyze(self, data: AnalysisInput) -> AnalysisResult:
        """Recomendaciones con datos que las sustentan y confianza; nunca causalidad."""
        ...
