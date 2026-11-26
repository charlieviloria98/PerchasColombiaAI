"""Errores de dominio de la integración con Google (mensajes en español, sin secretos)."""

from __future__ import annotations

from app.core.errors import AppError, ExternalServiceError, NotFoundError, ValidationAppError

REAUTH_MESSAGE = "Vuelva a conectar Google Drive: el permiso caducó o fue revocado."


class GoogleError(ExternalServiceError):
    """Error base de la integración con Google."""

    code = "google_error"
    message = "Google no respondió correctamente. Inténtelo de nuevo en unos minutos."


class GoogleNotConfiguredError(ValidationAppError):
    code = "google_sin_configurar"
    message = "Primero guarde el ID de cliente y el secreto de Google en el panel."


class GoogleNotConnectedError(AppError):
    status_code = 409
    code = "google_sin_conectar"
    message = "Google Drive no está conectado. Conéctelo desde Configuración."


class GoogleReauthRequiredError(AppError):
    """``invalid_grant``: el token caducó o fue revocado."""

    status_code = 409
    code = "google_reconexion_requerida"
    message = REAUTH_MESSAGE


class GoogleScopeMissingError(AppError):
    status_code = 409
    code = "google_permiso_faltante"
    message = "Esta función no está disponible porque falta un permiso de Google."


class GoogleApiError(GoogleError):
    code = "google_api"
    message = "Google rechazó la solicitud."


class GooglePermissionError(GoogleError):
    status_code = 403
    code = "google_permiso_denegado"
    message = "Google no permite esta operación con los permisos actuales."


class GoogleRateLimitError(GoogleError):
    status_code = 429
    code = "google_cuota"
    message = "Google limitó las solicitudes. Se reintentará más tarde."


class DriveNotFoundError(NotFoundError):
    code = "drive_no_encontrado"
    message = "No se encontró el elemento en Google Drive."


class OutsideRootError(AppError):
    """Un ``fileId`` fuera del árbol de la carpeta raíz configurada (T-21, F3-03)."""

    status_code = 403
    code = "fuera_de_la_carpeta_raiz"
    message = "Ese archivo no pertenece a la carpeta de contenido configurada."


class RootNotConfiguredError(ValidationAppError):
    code = "carpeta_raiz_sin_configurar"
    message = "Primero elija la carpeta raíz de contenido en Drive."


class DriveFileTooLargeError(ValidationAppError):
    code = "archivo_demasiado_grande"
    message = "El archivo supera el tamaño máximo permitido."


class DriveFileChangedError(ValidationAppError):
    code = "archivo_modificado"
    message = "El archivo cambió en Drive; hay que volver a validarlo."


class OAuthRejectedError(ValidationAppError):
    """Callback rechazado (state inválido, scopes de más, etc.)."""

    status_code = 400
    code = "oauth_rechazado"
    message = "No se pudo completar la conexión con Google."
