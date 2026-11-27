"""Enumeraciones del dominio (valores en español, guardados como texto)."""

from __future__ import annotations

import enum


class PublishStatus(enum.StrEnum):
    """Estados de ``jobs`` y ``post_targets``.

    PENDIENTE_APROBACION -> PROGRAMADO -> PROCESANDO -> PUBLICADO | FALLIDO | REPROGRAMADO | OMITIDO

    ``PENDIENTE_APROBACION`` (ADR-021): el dueño debe aprobar antes de que el motor pueda publicar.
    """

    PENDIENTE = "PENDIENTE"
    PENDIENTE_APROBACION = "PENDIENTE_APROBACION"
    PROGRAMADO = "PROGRAMADO"
    PROCESANDO = "PROCESANDO"
    PUBLICADO = "PUBLICADO"
    FALLIDO = "FALLIDO"
    REPROGRAMADO = "REPROGRAMADO"
    OMITIDO = "OMITIDO"


JobStatus = PublishStatus
PostTargetStatus = PublishStatus


class Platform(enum.StrEnum):
    FACEBOOK = "FACEBOOK"
    INSTAGRAM = "INSTAGRAM"
    TIKTOK = "TIKTOK"
    WHATSAPP = "WHATSAPP"


class JobType(enum.StrEnum):
    PUBLICAR = "PUBLICAR"
    SINCRONIZAR_DRIVE = "SINCRONIZAR_DRIVE"
    LEER_DOCUMENTO_MAESTRO = "LEER_DOCUMENTO_MAESTRO"
    GENERAR_TEXTO = "GENERAR_TEXTO"
    OBTENER_METRICAS = "OBTENER_METRICAS"
    RESPALDO = "RESPALDO"


class MediaType(enum.StrEnum):
    IMAGEN = "IMAGEN"
    VIDEO = "VIDEO"


class MediaStatus(enum.StrEnum):
    ACTIVO = "ACTIVO"
    ELIMINADO_EN_DRIVE = "ELIMINADO_EN_DRIVE"
    NO_APTO = "NO_APTO"


class AccountStatus(enum.StrEnum):
    DESCONECTADA = "DESCONECTADA"
    CONECTADA = "CONECTADA"
    EXPIRADA = "EXPIRADA"
    ERROR = "ERROR"


class CampaignStatus(enum.StrEnum):
    BORRADOR = "BORRADOR"
    ACTIVA = "ACTIVA"
    PAUSADA = "PAUSADA"
    FINALIZADA = "FINALIZADA"


class AIGenerationStatus(enum.StrEnum):
    APROBADA = "APROBADA"
    RECHAZADA = "RECHAZADA"
    ERROR = "ERROR"


class NotificationLevel(enum.StrEnum):
    INFO = "INFO"
    ADVERTENCIA = "ADVERTENCIA"
    ERROR = "ERROR"
    CRITICA = "CRITICA"


class BackupStatus(enum.StrEnum):
    EN_CURSO = "EN_CURSO"
    COMPLETADO = "COMPLETADO"
    FALLIDO = "FALLIDO"


class CompetitorSource(enum.StrEnum):
    MANUAL = "MANUAL"
    SUGERIDO_IA = "SUGERIDO_IA"


class CalendarKind(enum.StrEnum):
    FESTIVO = "FESTIVO"
    COMERCIAL = "COMERCIAL"
    LOCAL = "LOCAL"
