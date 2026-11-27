"""Excepciones de dominio del motor de IA (mensajes en español, sin exponer la clave).

Ningún mensaje incluye la clave de API, el texto del prompt ni el cuerpo de la respuesta del
proveedor: solo causas comprensibles para el dueño del negocio.
"""

from __future__ import annotations

from app.ai.models import GenerationMeta
from app.core.errors import AppError


class AIError(AppError):
    """Error base del motor de IA."""

    status_code = 502
    code = "ia_error"
    message = "El servicio de IA no pudo completar la solicitud."
    #: ¿Tiene sentido reintentar más tarde sin cambiar nada?
    retryable: bool = False
    #: Tokens y costo YA facturados por llamadas previas a este fallo (para registrarlos).
    meta: GenerationMeta | None = None


class AIKeyMissingError(AIError):
    status_code = 409
    code = "ia_clave_ausente"
    message = (
        "Falta la clave de Claude. Configúrala en el panel (Conexiones > Inteligencia artificial)."
    )


class AIAuthError(AIError):
    status_code = 502
    code = "ia_clave_invalida"
    message = "La clave de Claude no es válida o no tiene permisos. Revísala en el panel."


class AIBadRequestError(AIError):
    code = "ia_solicitud_invalida"
    message = "El servicio de IA rechazó la solicitud por un error de formato. No se reintenta."


class AIModelNotFoundError(AIError):
    status_code = 409
    code = "ia_modelo_no_encontrado"
    message = "El modelo de IA configurado no existe o no está disponible para tu cuenta."


class AIModelNotAllowedError(AIError):
    status_code = 422
    code = "ia_modelo_no_permitido"
    message = "El modelo de IA no está en la lista permitida."


class AIBillingError(AIError):
    code = "ia_facturacion"
    message = "El servicio de IA reporta un problema de facturación en la cuenta de Claude."


class AIRateLimitError(AIError):
    status_code = 429
    code = "ia_limite_de_uso"
    message = "El servicio de IA recibió demasiadas solicitudes. Se reintentará más tarde."
    retryable = True

    def __init__(self, retry_after_seconds: int = 60) -> None:
        super().__init__(
            "El servicio de IA recibió demasiadas solicitudes. "
            f"Reintenta en {retry_after_seconds} s."
        )
        self.retry_after_seconds = retry_after_seconds


class AIServerError(AIError):
    code = "ia_servidor"
    message = "El servicio de IA tiene un problema temporal. Se reintentará más tarde."
    retryable = True


class AIConnectionError(AIError):
    status_code = 503
    code = "ia_sin_conexion"
    message = "No hay conexión con el servicio de IA. Revisa tu conexión a Internet."
    retryable = True


class AIRefusalError(AIError):
    code = "ia_rechazo"
    message = "El modelo se negó a generar este contenido. Se descarta la generación."

    def __init__(self, category: str | None = None) -> None:
        super().__init__()
        self.category = category


class AITruncatedError(AIError):
    code = "ia_truncado"
    message = "La respuesta de la IA quedó incompleta (límite de tokens). Se descarta."


class AIUnexpectedStopError(AIError):
    code = "ia_parada_inesperada"
    message = "La IA terminó la respuesta de forma inesperada. Se descarta la generación."


class AIInvalidOutputError(AIError):
    code = "ia_salida_invalida"
    message = "La respuesta de la IA no cumple el formato esperado. Se descarta."


class AIBudgetExceededError(AIError):
    status_code = 429
    code = "ia_tope_alcanzado"
    message = (
        "Se alcanzó el tope de gasto de IA. La generación de textos se detiene "
        "hasta el próximo periodo."
    )
