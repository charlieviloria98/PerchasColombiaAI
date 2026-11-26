"""Excepciones de dominio y manejadores de errores de la API.

Todas las respuestas de error tienen la forma ``{"error": {"code", "message"}}``,
con mensajes en español, sin trazas ni secretos.
"""

from __future__ import annotations

from typing import cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    """Error de dominio base."""

    status_code: int = 500
    code: str = "error_interno"
    message: str = "Ocurrió un error inesperado. Inténtalo de nuevo."

    def __init__(self, message: str | None = None, *, code: str | None = None) -> None:
        super().__init__(message or self.message)
        if message is not None:
            self.message = message
        if code is not None:
            self.code = code


class NotFoundError(AppError):
    status_code = 404
    code = "no_encontrado"
    message = "No se encontró el recurso solicitado."


class ConflictError(AppError):
    status_code = 409
    code = "conflicto"
    message = "La operación entra en conflicto con el estado actual."


class ValidationAppError(AppError):
    status_code = 422
    code = "validacion"
    message = "Los datos enviados no son válidos."


class ForbiddenError(AppError):
    status_code = 403
    code = "prohibido"
    message = "No tienes permiso para realizar esta acción."


class SecurityError(AppError):
    """Petición rechazada por las defensas locales (Host, Origin, CSRF)."""

    status_code = 403
    code = "seguridad"
    message = "Petición rechazada por seguridad."


class ConfirmationRequiredError(AppError):
    """Acción crítica que exige confirmación explícita (código de 4 dígitos, Fase 7)."""

    status_code = 428
    code = "confirmacion_requerida"
    message = "Esta acción exige una confirmación adicional."


class ExternalServiceError(AppError):
    status_code = 502
    code = "servicio_externo"
    message = "Un servicio externo no respondió correctamente."


class SecretStoreError(AppError):
    status_code = 500
    code = "boveda_de_secretos"
    message = "No se pudo acceder al Administrador de credenciales."


def error_body(code: str, message: str) -> dict[str, dict[str, str]]:
    """Cuerpo estándar de error."""
    return {"error": {"code": code, "message": message}}


_HTTP_MESSAGES: dict[int, tuple[str, str]] = {
    401: ("sesion_requerida", "Abre Perchas desde el acceso directo para iniciar sesión."),
    404: ("no_encontrado", "No se encontró el recurso solicitado."),
    405: ("metodo_no_permitido", "Método no permitido para este recurso."),
    408: ("tiempo_agotado", "La petición tardó demasiado en llegar completa."),
    413: ("cuerpo_demasiado_grande", "El cuerpo de la petición supera el tamaño permitido."),
    415: ("tipo_contenido_invalido", "El tipo de contenido debe ser application/json."),
}


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    err = cast(AppError, exc)
    return JSONResponse(error_body(err.code, err.message), status_code=err.status_code)


async def _validation_handler(_: Request, exc: Exception) -> JSONResponse:
    exc = cast(RequestValidationError, exc)
    fields = sorted(
        {".".join(str(p) for p in e["loc"] if p != "body") for e in exc.errors()} - {""}
    )
    detail = f" Revisa: {', '.join(fields)}." if fields else ""
    return JSONResponse(
        error_body("validacion", "Los datos enviados no son válidos." + detail),
        status_code=422,
    )


async def _http_handler(_: Request, exc: Exception) -> JSONResponse:
    http_exc = cast(StarletteHTTPException, exc)
    code, message = _HTTP_MESSAGES.get(
        http_exc.status_code, ("error_http", "No se pudo completar la solicitud.")
    )
    return JSONResponse(error_body(code, message), status_code=http_exc.status_code)


def register_error_handlers(app: FastAPI) -> None:
    """Registra los manejadores.

    Los errores 500 inesperados los captura el middleware de seguridad (para que
    también lleven las cabeceras de seguridad).
    """
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
