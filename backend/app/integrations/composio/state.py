"""Estado persistido de cada publicación hecha por Composio (huella de idempotencia local).

Vive en la tabla ``settings`` (clave ``composio.pub.<huella>``): sin migración nueva. Guarda SOLO
identificadores y estados (la clave de idempotencia se guarda como huella SHA-256, nunca el
texto, ni el archivo, ni datos de clientes). Se escribe ANTES de enviar y justo DESPUÉS de cada
respuesta, así un corte del proceso nunca pierde el ``creation_id`` ni la marca de "envío dudoso".

Estados: ENVIANDO, CONTENEDOR_CREADO (con ``creation_id``), PUBLICANDO, VERIFICANDO, PUBLICADO,
FALLIDO e INCIERTO.
"""

from __future__ import annotations

import enum
import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.automation.db import read_session, write_session
from app.integrations.composio.constants import KEY_PUB_PREFIX
from app.models.config_models import Setting
from app.repositories.settings_repository import SettingsRepository


class PubState(enum.StrEnum):
    ENVIANDO = "ENVIANDO"
    CONTENEDOR_CREADO = "CONTENEDOR_CREADO"
    PUBLICANDO = "PUBLICANDO"
    VERIFICANDO = "VERIFICANDO"
    PUBLICADO = "PUBLICADO"
    FALLIDO = "FALLIDO"
    INCIERTO = "INCIERTO"


def fingerprint(idempotency_key: str) -> str:
    return hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:32]


@dataclass
class PubRecord:
    fingerprint: str
    platform: str
    state: PubState = PubState.ENVIANDO
    creation_id: str | None = None
    creation_at: datetime | None = None
    #: Inicio del ÚLTIMO envío de escritura de publicación (ventana de búsqueda en los logs).
    write_started_at: datetime | None = None
    write_attempts: int = 0
    #: Hubo un envío de publicación cuyo resultado no se conoce todavía.
    unresolved: bool = False
    #: Se confirmó que lo enviado NO existe en la red (permite UN reintento).
    confirmed_not_published: bool = False
    external_id: str | None = None
    permalink: str | None = None
    unknown_checks: int = 0
    owner_notified: bool = False
    log_ids: list[str] = field(default_factory=list)
    #: Herramienta de publicación usada (para buscar en los logs de Composio).
    tool: str | None = None
    #: Primeros caracteres del texto PÚBLICO publicado (para reconocer el post en la red).
    text_probe: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "fingerprint": self.fingerprint,
            "platform": self.platform,
            "state": self.state.value,
            "creation_id": self.creation_id,
            "creation_at": _iso(self.creation_at),
            "write_started_at": _iso(self.write_started_at),
            "write_attempts": self.write_attempts,
            "unresolved": self.unresolved,
            "confirmed_not_published": self.confirmed_not_published,
            "external_id": self.external_id,
            "permalink": self.permalink,
            "unknown_checks": self.unknown_checks,
            "owner_notified": self.owner_notified,
            "log_ids": self.log_ids[-5:],
            "tool": self.tool,
            "text_probe": self.text_probe,
        }

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> PubRecord:
        return cls(
            fingerprint=str(raw["fingerprint"]),
            platform=str(raw["platform"]),
            state=PubState(raw.get("state", PubState.ENVIANDO.value)),
            creation_id=raw.get("creation_id"),
            creation_at=_parse(raw.get("creation_at")),
            write_started_at=_parse(raw.get("write_started_at")),
            write_attempts=int(raw.get("write_attempts", 0)),
            unresolved=bool(raw.get("unresolved", False)),
            confirmed_not_published=bool(raw.get("confirmed_not_published", False)),
            external_id=raw.get("external_id"),
            permalink=raw.get("permalink"),
            unknown_checks=int(raw.get("unknown_checks", 0)),
            owner_notified=bool(raw.get("owner_notified", False)),
            log_ids=[str(x) for x in raw.get("log_ids", [])][-5:],
            tool=raw.get("tool"),
            text_probe=raw.get("text_probe"),
        )


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _parse(value: Any) -> datetime | None:
    return datetime.fromisoformat(value) if isinstance(value, str) else None


class PubStateStore:
    """Lectura y escritura atómica de ``PubRecord`` (un registro por publicación)."""

    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    @staticmethod
    def _key(fp: str) -> str:
        return f"{KEY_PUB_PREFIX}{fp}"

    def get(self, idempotency_key: str) -> PubRecord | None:
        with read_session(self._factory) as session:
            row = session.get(Setting, self._key(fingerprint(idempotency_key)))
            if row is None or not isinstance(row.value, dict):
                return None
            try:
                return PubRecord.from_json(row.value)
            except (KeyError, ValueError, TypeError):
                return None

    def save(self, record: PubRecord) -> None:
        with write_session(self._factory) as session:
            SettingsRepository(session).upsert(
                self._key(record.fingerprint),
                record.to_json(),
                "Estado de una publicación por Composio (sin datos de clientes)",
            )

    def new(self, idempotency_key: str, platform: str) -> PubRecord:
        return PubRecord(fingerprint=fingerprint(idempotency_key), platform=platform)
