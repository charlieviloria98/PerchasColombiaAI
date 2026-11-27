"""Errores del cliente de Composio.

Los mensajes son fijos y en español: NUNCA incluyen la clave, el cuerpo de la petición ni la
respuesta cruda del servicio. ``detail`` guarda, como mucho, un texto corto y redactado de
Composio para el registro técnico.
"""

from __future__ import annotations


class ComposioError(Exception):
    """Base de los errores de Composio."""

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.detail = detail


class ComposioNotConfiguredError(ComposioError):
    """No hay clave de Composio guardada."""

    def __init__(self) -> None:
        super().__init__("Composio no está configurado: falta la clave de API.")


class ComposioNotSentError(ComposioError):
    """La petición NO llegó a Composio (sin conexión, destino bloqueado): no hubo efecto."""


class ComposioAccountError(ComposioError):
    """401/403/422: la cuenta o la clave ya no sirven; hay que volver a conectar."""


class ComposioBalanceError(ComposioError):
    """402: el saldo o el plan de Composio se agotó."""


class ComposioToolObsoleteError(ComposioError):
    """410: la herramienta quedó obsoleta."""


class ComposioRateLimitedError(ComposioError):
    """429: Composio pide esperar."""

    def __init__(self, retry_after_seconds: float) -> None:
        super().__init__("Composio pidió esperar antes de volver a intentar.")
        self.retry_after_seconds = retry_after_seconds


class ComposioAmbiguousError(ComposioError):
    """408/5xx/timeout/respuesta ilegible: NO se sabe si la herramienta se ejecutó."""


class ComposioRejectedError(ComposioError):
    """La petición se ejecutó (o se rechazó) y falló de forma definitiva (400/404/413 o
    ``successful=false``)."""


class ComposioUnavailableError(ComposioError):
    """Una LECTURA no tuvo éxito tras los reintentos (no implica nada sobre escrituras)."""


class UnsafeArgumentsError(ComposioError):
    """Los argumentos incluyen una clave no permitida (posible dato de cliente o secreto)."""
