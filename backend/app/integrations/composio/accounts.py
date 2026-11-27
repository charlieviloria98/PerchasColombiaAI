"""Cuentas de Composio elegidas por el dueño para cada red, y ajustes (sin secretos).

Guardado en ``settings``: ``composio.accounts`` (una entrada por red) y ``composio.config``
(versión del toolkit con fecha). La clave de API NO está aquí: vive solo en el ``SecretStore``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.automation.db import read_session, write_session
from app.integrations.composio.constants import DEFAULT_TOOLKIT_VERSION, KEY_ACCOUNTS, KEY_CONFIG
from app.models.config_models import Setting
from app.models.enums import Platform
from app.repositories.settings_repository import SettingsRepository

SUPPORTED_PLATFORMS = (Platform.FACEBOOK, Platform.INSTAGRAM)
ACCOUNT_ID = re.compile(r"^[A-Za-z0-9_\-]{3,100}$")
TARGET_ID = re.compile(r"^[0-9]{3,30}$")
VERSION = re.compile(r"^[0-9]{8}_[0-9]{2}$")


@dataclass(frozen=True)
class SelectedAccount:
    platform: Platform
    connected_account_id: str
    target_id: str  # page_id (Facebook) o ig_user_id (Instagram)
    label: str = ""
    disconnected_reason: str | None = None

    @property
    def usable(self) -> bool:
        return self.disconnected_reason is None


class ComposioSettingsStore:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    # -- cuentas ------------------------------------------------------------------------------
    def _load(self, session: Session) -> dict[str, Any]:
        row = session.get(Setting, KEY_ACCOUNTS)
        return dict(row.value) if row is not None and isinstance(row.value, dict) else {}

    def get(self, platform: Platform) -> SelectedAccount | None:
        with read_session(self._factory) as session:
            raw = self._load(session).get(platform.value)
        if not isinstance(raw, dict):
            return None
        account_id, target_id = raw.get("connected_account_id"), raw.get("target_id")
        if not isinstance(account_id, str) or not isinstance(target_id, str):
            return None
        reason = raw.get("disconnected_reason")
        return SelectedAccount(
            platform=platform,
            connected_account_id=account_id,
            target_id=target_id,
            label=str(raw.get("label", "")),
            disconnected_reason=reason if isinstance(reason, str) else None,
        )

    def all(self) -> dict[Platform, SelectedAccount]:
        found: dict[Platform, SelectedAccount] = {}
        for platform in SUPPORTED_PLATFORMS:
            selected = self.get(platform)
            if selected is not None:
                found[platform] = selected
        return found

    def select(self, account: SelectedAccount) -> None:
        """Guarda la elección (y limpia cualquier marca de desconexión anterior)."""
        if not ACCOUNT_ID.match(account.connected_account_id) or not TARGET_ID.match(
            account.target_id
        ):
            raise ValueError("Identificadores de cuenta no válidos.")
        with write_session(self._factory) as session:
            data = self._load(session)
            data[account.platform.value] = {
                "connected_account_id": account.connected_account_id,
                "target_id": account.target_id,
                "label": account.label[:100],
            }
            SettingsRepository(session).upsert(
                KEY_ACCOUNTS, data, "Cuentas de Composio elegidas (sin secretos)"
            )

    def mark_disconnected(self, platform: Platform, reason: str) -> None:
        with write_session(self._factory) as session:
            data = self._load(session)
            entry = data.get(platform.value)
            if isinstance(entry, dict):
                entry["disconnected_reason"] = reason[:200]
                SettingsRepository(session).upsert(KEY_ACCOUNTS, data)

    def clear_accounts(self) -> None:
        with write_session(self._factory) as session:
            row = session.get(Setting, KEY_ACCOUNTS)
            if row is not None:
                session.delete(row)

    # -- ajustes ------------------------------------------------------------------------------
    def toolkit_version(self) -> str:
        """Versión del toolkit FIJADA con fecha (``AAAAMMDD_NN``); configurable."""
        with read_session(self._factory) as session:
            row = session.get(Setting, KEY_CONFIG)
            value = (
                row.value.get("toolkit_version") if row and isinstance(row.value, dict) else None
            )
        return value if isinstance(value, str) and VERSION.match(value) else DEFAULT_TOOLKIT_VERSION

    def set_toolkit_version(self, version: str) -> None:
        if not VERSION.match(version):
            raise ValueError("La versión debe tener la forma AAAAMMDD_NN.")
        with write_session(self._factory) as session:
            SettingsRepository(session).upsert(
                KEY_CONFIG, {"toolkit_version": version}, "Ajustes de Composio"
            )
