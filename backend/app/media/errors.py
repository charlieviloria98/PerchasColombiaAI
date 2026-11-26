"""Errores del procesador multimedia (mensajes en español, aptos para el usuario)."""

from __future__ import annotations

from app.core.errors import AppError


class MediaError(AppError):
    """Error base del procesador multimedia."""

    status_code = 422
    code = "error_multimedia"
    message = "No se pudo procesar el archivo multimedia."


class MediaRejectedError(MediaError):
    """El archivo no es válido o no está permitido (se rechaza sin procesarlo)."""

    code = "medio_rechazado"
    message = "El archivo multimedia fue rechazado."


class MediaToolError(MediaError):
    """Fallo de FFmpeg/FFprobe (ausente, caído, salida inválida)."""

    status_code = 500
    code = "herramienta_multimedia"
    message = "La herramienta de video no pudo completar la operación."


class MediaTimeoutError(MediaToolError):
    """Un subproceso superó su tiempo máximo y fue terminado."""

    code = "tiempo_agotado"
    message = "El procesamiento tardó demasiado y fue cancelado."


class PathConfinementError(MediaError):
    """Una ruta intentó salir del directorio de trabajo."""

    code = "ruta_no_permitida"
    message = "La ruta del archivo no está permitida."


class NotAdaptableError(MediaError):
    """El archivo no puede cumplir el perfil sin perder contenido esencial."""

    code = "no_adaptable"
    message = "El archivo no se puede adaptar a esta plataforma sin perder contenido."
