"""Configuración de la aplicación (pydantic-settings).

El host es fijo (127.0.0.1) y NO es configurable: solo se puede cambiar el puerto.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Final

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.logging import TOKEN_FORMAT_PATTERNS

HOST: Final[str] = "127.0.0.1"
DEFAULT_PORT: Final[int] = 8765
TIMEZONE: Final[str] = "America/Bogota"
APP_DIR_NAME: Final[str] = "PerchasColombiaAI"


# Variables de entorno que intentarían cambiar la interfaz de red (F1-01, T-09).
HOST_ENV_VARS: Final[tuple[str, ...]] = ("PERCHAS_HOST", "HOST", "UVICORN_HOST")
# Nombres que delatan un secreto (F1-08, T-12): *_TOKEN, *_SECRET, *_KEY, *_PASSWORD...
_SECRET_NAME = re.compile(
    r"(?i)(token|secret|passw(or)?d|passphrase|credential|api[_-]?key|private[_-]?key|(^|_)key$)"
)


def assert_loopback_only(environ: Mapping[str, str] | None = None) -> None:
    """Termina el proceso si el entorno pide otra interfaz que 127.0.0.1 (F1-01)."""
    env = os.environ if environ is None else environ
    for name in HOST_ENV_VARS:
        value = env.get(name, "").strip()
        if value and value != HOST:
            raise SystemExit(
                f"Perchas solo puede escuchar en {HOST}. La variable {name} pide otra interfaz; "
                "elimínala. Exponer la app a la red exige una decisión de seguridad aprobada."
            )


def _parse_env_file(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.removeprefix("export ").partition("=")
        entries[name.strip()] = value.strip().strip("\"'")
    return entries


def find_secret_violations(entries: Mapping[str, str]) -> list[str]:
    """Nombres de variables que parecen secretos, por nombre o por patrón de valor."""
    bad: list[str] = []
    for name, value in entries.items():
        by_name = bool(_SECRET_NAME.search(name)) and bool(value)
        by_value = any(p.search(value) for p in TOKEN_FORMAT_PATTERNS)
        if by_name or by_value:
            bad.append(name)
    return sorted(bad)


def ensure_no_secrets_in_config(
    environ: Mapping[str, str] | None = None, env_files: Iterable[Path] | None = None
) -> None:
    """Rechaza secretos en ``.env`` o en variables ``PERCHAS_*`` (F1-08).

    Los secretos viven solo en el Administrador de credenciales. El mensaje lista NOMBRES de
    variables, nunca valores.
    """
    env = os.environ if environ is None else environ
    entries: dict[str, str] = {k: v for k, v in env.items() if k.upper().startswith("PERCHAS_")}
    for path in env_files if env_files is not None else _default_env_files():
        if path.is_file():
            entries.update({f"{path.name}:{k}": v for k, v in _parse_env_file(path).items()})
    bad = find_secret_violations(entries)
    if bad:
        raise SystemExit(
            "Perchas no arranca: la configuración contiene secretos ("
            + ", ".join(bad)
            + "). Los secretos solo se guardan en el Administrador de credenciales de Windows; "
            "quítalos del .env o del entorno y vuelve a intentarlo."
        )


def _default_env_files() -> list[Path]:
    backend = Path(__file__).resolve().parents[2]
    candidates = [Path.cwd() / ".env", backend / ".env", backend.parent / ".env"]
    unique: dict[Path, None] = {}
    for candidate in candidates:
        unique[candidate.resolve()] = None
    return list(unique)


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
    #: Carpeta del panel compilado (``frontend/dist``); la instalación puede definirla.
    panel_dir: Path | None = None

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
    def panel_path(self) -> Path:
        """Carpeta del panel compilado que el backend sirve en ``/``."""
        if self.panel_dir is not None:
            return self.panel_dir
        return Path(__file__).resolve().parents[3] / "frontend" / "dist"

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

    @property
    def run_dir(self) -> Path:
        """Archivos efímeros del proceso (token de arranque)."""
        return self.data_dir / "run"

    @property
    def bootstrap_token_path(self) -> Path:
        return self.run_dir / "bootstrap.token"

    def ensure_dirs(self) -> None:
        """Crea data/, tmp/, logs/, backups/ y run/ si no existen."""
        for path in (self.db_dir, self.tmp_dir, self.logs_dir, self.backups_dir, self.run_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Ajustes cacheados del proceso (se evalúan al primer uso, no al importar)."""
    assert_loopback_only()
    ensure_no_secrets_in_config()
    return Settings()
