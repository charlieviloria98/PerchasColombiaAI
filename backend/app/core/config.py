"""Configuración de la aplicación (pydantic-settings).

En el equipo del dueño el host es fijo (127.0.0.1) y NO es configurable: solo se puede cambiar el
puerto. El modo `servidor` (Etapa 3, ADR-028) es para el hosting: contenedor detrás de un proxy
HTTPS, con una URL pública fija.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Final, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.logging import TOKEN_FORMAT_PATTERNS, register_secret

HOST: Final[str] = "127.0.0.1"
#: Etapa 3: en modo servidor (contenedor detrás del proxy HTTPS del hosting).
SERVER_BIND_HOST: Final[str] = "0.0.0.0"  # noqa: S104 - solo en modo servidor (ADR-028)
MODE_SERVER: Final[str] = "servidor"
#: Única variable secreta admitida, y solo en modo servidor (ADR-028).
MASTER_KEY_ENV: Final[str] = "PERCHAS_CLAVE_MAESTRA"
#: M-2: secreto compartido con Vercel (cabecera ``x-origin-secret``). Solo en modo servidor y
#: solo como variable secreta del entorno de la plataforma (nunca en un .env).
ORIGIN_SECRET_ENV: Final[str] = "PERCHAS_ORIGIN_SECRET"  # noqa: S105 (variable de entorno, no valor)
ORIGIN_SECRET_MIN_LENGTH: Final[int] = 32
DEFAULT_PORT: Final[int] = 8765
TIMEZONE: Final[str] = "America/Bogota"
APP_DIR_NAME: Final[str] = "PerchasColombiaAI"
#: REDXORIA: superadministrador por defecto (``PERCHAS_ADMIN_CORREO`` lo cambia).
DEFAULT_SUPERADMIN_EMAIL: Final[str] = "redxoria@gmail.com"
_SUPERADMIN_EMAIL: Final[re.Pattern[str]] = re.compile(
    r"^[^@\s<>\"'(),;:\\\[\]]{1,64}@[A-Za-z0-9.-]{1,189}\.[A-Za-z]{2,24}$"
)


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
    environ: Mapping[str, str] | None = None,
    env_files: Iterable[Path] | None = None,
    *,
    allowed_env: Iterable[str] = (),
) -> None:
    """Rechaza secretos en ``.env`` o en variables ``PERCHAS_*`` (F1-08).

    Los secretos viven solo en el Administrador de credenciales. El mensaje lista NOMBRES de
    variables, nunca valores. ``allowed_env``: variables del ENTORNO (nunca de un ``.env``)
    admitidas; solo la clave maestra en modo servidor (ADR-028).
    """
    env = os.environ if environ is None else environ
    allowed = {name.upper() for name in allowed_env}
    entries: dict[str, str] = {
        k: v
        for k, v in env.items()
        if k.upper().startswith("PERCHAS_") and k.upper() not in allowed
    }
    for path in env_files if env_files is not None else _default_env_files():
        if path.is_file():
            entries.update({f"{path.name}:{k}": v for k, v in _parse_env_file(path).items()})
    bad = find_secret_violations(entries)
    # La clave maestra (ADR-028) es secreta aunque su nombre no lo delate: nunca en un .env.
    bad += [
        name
        for name, value in entries.items()
        if name.upper().rsplit(":", 1)[-1] == MASTER_KEY_ENV and value and name not in bad
    ]
    bad.sort()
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

    #: ``hide_input_in_errors``: un error de validación nunca imprime los valores recibidos
    #: (``PERCHAS_ORIGIN_SECRET`` es secreto).
    model_config = SettingsConfigDict(
        env_prefix="PERCHAS_", extra="ignore", hide_input_in_errors=True
    )

    port: int = Field(default=DEFAULT_PORT, ge=1024, le=65535)
    data_dir: Path = Field(default_factory=default_data_dir)
    timezone: str = TIMEZONE
    #: Carpeta del panel compilado (``frontend/dist``); la instalación puede definirla.
    panel_dir: Path | None = None
    #: Etapa 3 (ADR-028): ``local`` (equipo del dueño, por defecto) o ``servidor`` (hosting).
    modo: Literal["local", "servidor"] = "local"
    #: Solo en modo servidor: URL pública HTTPS del panel, p. ej. ``https://panel.ejemplo.co``.
    url_publica: str | None = None
    #: Solo en modo servidor: otros valores de Host aceptados, separados por comas (p. ej. el
    #: del chequeo de salud de la plataforma o el dominio propio del backend detrás de Vercel).
    hosts_extra: str = ""
    #: REDXORIA: único correo que puede ser administrador de la plataforma (superadministrador).
    #: Se compara en minúsculas y Google debe confirmar ``email_verified``. Se aplica siempre en
    #: modo servidor; en el equipo local solo si ``PERCHAS_ADMIN_UNICO=true``.
    admin_correo: str = DEFAULT_SUPERADMIN_EMAIL
    #: Solo para el modo local: activa la regla del administrador único (en servidor, siempre).
    admin_unico: bool = False
    #: M-2 (solo modo servidor): secreto que Vercel añade a cada petición reenviada en la
    #: cabecera ``x-origin-secret``. Si está definido, el motor rechaza (403) toda petición que
    #: no lo traiga, salvo ``/api/health``. Sin definir, el motor acepta peticiones directas
    #: (despliegue de un solo contenedor sin Vercel) y el arranque lo avisa en el registro.
    origin_secret: SecretStr | None = None
    #: M-2: ``true`` hace obligatorio ``PERCHAS_ORIGIN_SECRET`` (el motor no arranca sin él).
    requiere_origen_vercel: bool = False

    @model_validator(mode="after")
    def _check_server_mode(self) -> Settings:
        if self.modo != MODE_SERVER:
            return self
        url = (self.url_publica or "").strip()
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
        ):
            raise ValueError(
                "En modo servidor PERCHAS_URL_PUBLICA debe ser la dirección HTTPS del panel, "
                "sin ruta (por ejemplo https://panel.ejemplo.co)."
            )
        self.url_publica = f"https://{parsed.netloc.lower()}"
        return self

    @model_validator(mode="after")
    def _check_admin_email(self) -> Settings:
        email = (self.admin_correo or "").strip().lower()
        invalid = len(email) > 254 or not _SUPERADMIN_EMAIL.match(email) or ".." in email
        if (self.is_server or self.admin_unico) and invalid:
            raise ValueError(
                "PERCHAS_ADMIN_CORREO debe ser un correo válido, por ejemplo "
                f"{DEFAULT_SUPERADMIN_EMAIL}."
            )
        self.admin_correo = email
        return self

    @model_validator(mode="after")
    def _check_origin_secret(self) -> Settings:
        if not self.is_server:
            self.origin_secret = None  # el equipo local no usa (ni admite) este secreto
            return self
        value = self.origin_secret.get_secret_value().strip() if self.origin_secret else ""
        if not value:
            self.origin_secret = None
            if self.requiere_origen_vercel:
                raise ValueError(
                    f"PERCHAS_REQUIERE_ORIGEN_VERCEL está activo pero falta la variable secreta "
                    f"{ORIGIN_SECRET_ENV}. Defínala en la plataforma de hosting (y en Vercel)."
                )
            return self
        if len(value) < ORIGIN_SECRET_MIN_LENGTH:
            # Nunca se incluye el valor en el mensaje.
            raise ValueError(
                f"{ORIGIN_SECRET_ENV} debe tener al menos {ORIGIN_SECRET_MIN_LENGTH} caracteres. "
                'Genere uno con: python3 -c "import secrets;print(secrets.token_urlsafe(48))"'
            )
        register_secret(value)  # el logger redacta su valor literal
        self.origin_secret = SecretStr(value)
        return self

    @property
    def origin_secret_value(self) -> str | None:
        """Secreto de origen activo (solo modo servidor), o ``None`` si no se exige."""
        return self.origin_secret.get_secret_value() if self.origin_secret else None

    @property
    def superadmin_email(self) -> str | None:
        """Correo del único administrador permitido, o ``None`` si la regla no aplica."""
        if self.is_server or self.admin_unico:
            return self.admin_correo
        return None

    @property
    def is_server(self) -> bool:
        return self.modo == MODE_SERVER

    @property
    def public_base_url(self) -> str:
        """Dirección con la que el navegador ve el panel (vuelta de Google, enlaces)."""
        if self.is_server and self.url_publica:
            return self.url_publica
        return f"http://{HOST}:{self.port}"

    @property
    def host(self) -> str:
        """127.0.0.1 en el equipo; en modo servidor, todas las interfaces del contenedor."""
        return SERVER_BIND_HOST if self.is_server else HOST

    @property
    def allowed_hosts(self) -> frozenset[str]:
        """Valores permitidos de la cabecera Host (anti DNS-rebinding)."""
        if self.is_server:
            public = urlsplit(self.public_base_url).netloc
            extra = {h.strip().lower() for h in self.hosts_extra.split(",") if h.strip()}
            return frozenset({public, *extra})
        return frozenset({f"127.0.0.1:{self.port}", f"localhost:{self.port}"})

    @property
    def allowed_origins(self) -> frozenset[str]:
        """Orígenes permitidos (locales, o solo la URL pública en modo servidor)."""
        if self.is_server:
            return frozenset({self.public_base_url})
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
    if not server_mode_requested():
        assert_loopback_only()
        ensure_no_secrets_in_config()
    else:
        # Etapa 3 (ADR-028): en el hosting se escucha en el contenedor y la clave maestra
        # llega como variable secreta de la plataforma (nunca desde un .env).
        ensure_no_secrets_in_config(allowed_env=(MASTER_KEY_ENV, ORIGIN_SECRET_ENV))
        settings = Settings()
        # Como la clave maestra: FFmpeg y otros procesos hijos no heredan el secreto de origen.
        os.environ.pop(ORIGIN_SECRET_ENV, None)
        return settings
    return Settings()


def server_mode_requested(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return env.get("PERCHAS_MODO", "").strip().lower() == MODE_SERVER
