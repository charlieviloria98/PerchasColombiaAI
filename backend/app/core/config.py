"""Configuración de la aplicación (pydantic-settings).

El host es fijo (127.0.0.1) y NO es configurable: solo se puede cambiar el puerto.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Final

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

HOST: Final[str] = "127.0.0.1"
DEFAULT_PORT: Final[int] = 8765
TIMEZONE: Final[str] = "America/Bogota"
APP_DIR_NAME: Final[str] = "PerchasColombiaAI"


def default_data_dir() -> Path:
    """Directorio de datos: %LOCALAPPDATA%\\PerchasColombiaAI (nunca dentro del repo)."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    return root / APP_DIR_NAME


class Settings(BaseSettings):
    """Ajustes del proceso. Variables de entorno con prefijo ``PERCHAS_``."""

    model_config = SettingsConfigDict(env_prefix="PERCHAS_", extra="ignore")

    port: int = Field(default=DEFAULT_PORT, ge=1024, le=65535)
    data_dir: Path = Field(default_factory=default_data_dir)
    timezone: str = TIMEZONE

    @property
    def host(self) -> str:
        """Siempre 127.0.0.1; no existe forma de configurarlo."""
        return HOST

    @property
    def allowed_hosts(self) -> frozenset[str]:
        """Valores permitidos de la cabecera Host (anti DNS-rebinding)."""
        return frozenset({f"127.0.0.1:{self.port}", f"localhost:{self.port}"})

    @property
    def allowed_origins(self) -> frozenset[str]:
        """Orígenes locales permitidos."""
        return frozenset({f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"})

    @property
    def db_dir(self) -> Path:
        return self.data_dir / "data"

    @property
    def db_path(self) -> Path:
        return self.db_dir / "perchas.db"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    def ensure_dirs(self) -> None:
        """Crea data/, tmp/, logs/ y backups/ si no existen."""
        for path in (self.db_dir, self.tmp_dir, self.logs_dir, self.backups_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Ajustes cacheados del proceso (se evalúan al primer uso, no al importar)."""
    return Settings()
