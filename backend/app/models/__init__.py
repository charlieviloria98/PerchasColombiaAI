"""Modelos ORM (SQLAlchemy 2). Importar este paquete registra todas las tablas."""

from app.models.accounts import Cliente, Usuario
from app.models.ai_analytics import (
    AdBudgetWeek,
    AIGeneration,
    AIUsageDaily,
    Backup,
    CommercialCalendar,
    Competitor,
    Metric,
    Notification,
)
from app.models.audit import AuditEvent, ErrorLog
from app.models.base import Base
from app.models.campaigns import Campaign, CampaignProduct, PriorityRule, Promotion
from app.models.config_models import PlatformAccount, SecretRef, Setting
from app.models.content import ContentCategory, MasterDocVersion, MediaFile
from app.models.fuentes import FuenteAutorizada, FuenteLectura, FuentePublicacion
from app.models.publishing import Job, JobEvent, Post, PostTarget, ScheduleSlot

__all__ = [
    "AIGeneration",
    "AIUsageDaily",
    "AdBudgetWeek",
    "AuditEvent",
    "Backup",
    "Base",
    "Campaign",
    "CampaignProduct",
    "Cliente",
    "CommercialCalendar",
    "Competitor",
    "ContentCategory",
    "ErrorLog",
    "FuenteAutorizada",
    "FuenteLectura",
    "FuentePublicacion",
    "Job",
    "JobEvent",
    "MasterDocVersion",
    "MediaFile",
    "Metric",
    "Notification",
    "PlatformAccount",
    "Post",
    "PostTarget",
    "PriorityRule",
    "Promotion",
    "ScheduleSlot",
    "SecretRef",
    "Setting",
    "Usuario",
]
