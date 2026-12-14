"""Respaldos manuales cifrados y restauración en modo seguro (RF-24, C-08, F9-01..F9-04).

Qué contiene un respaldo: una copia CONSISTENTE de la base SQLite (API de backup de ``sqlite3``,
sin tocar el archivo en uso) y un volcado de los ajustes no secretos, con su manifiesto SHA-256,
todo cifrado con AES-256-GCM (frase de paso del dueño, clave por scrypt).

Qué NO contiene: los secretos del SecretStore (claves de Claude y de Composio, tokens de Google,
``k_audit``). Tras restaurar en otro equipo hay que RECONECTAR las cuentas.

Restaurar: valida todo ANTES de tocar nada (etiqueta AEAD, manifiesto, ``integrity_check``,
``foreign_key_check``, comparación exacta de ``sqlite_master`` con el esquema de la revisión,
rangos de configuración), pausa la automatización, hace un respaldo previo automático, reemplaza
el contenido y deja todo en pausa; los trabajos vencidos pasan a OMITIDO.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO, Final, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import __version__
from app.automation.constants import (
    HARD_MAX_CONTENTS_PER_DAY,
    HARD_MAX_OVERDUE_AT_START,
    HARD_MAX_PER_PLATFORM_24H,
    OVERDUE_GRACE,
)
from app.automation.db import WRITE_LOCK
from app.automation.engine import AutomationEngine
from app.backups.container import (
    DB_ENTRY,
    SETTINGS_ENTRY,
    BackupFormatError,
    pack,
    sha256_hex,
    unpack,
)
from app.backups.crypto import (
    MAX_FILE_BYTES,
    BackupCryptoError,
    decrypt,
    encrypt,
    normalize_passphrase,
)
from app.backups.destination import (
    FILE_PREFIX,
    FILE_SUFFIX,
    new_backup_path,
    resolve_destination,
)
from app.backups.transfer import import_backup
from app.core.audit import AuditService, verify_chain
from app.core.clock import Clock
from app.core.errors import (
    AppError,
    ConfirmationRequiredError,
    NotFoundError,
)
from app.core.logging import redact_text
from app.core.real_mode import NETWORKS, REAL_MODE_KEY
from app.models.ai_analytics import Backup
from app.models.config_models import Setting
from app.models.enums import BackupStatus, PublishStatus
from app.models.publishing import Job
from app.schemas.backups import BackupItem, BackupPage, BackupValidation, RestoreOut
from app.services.notification_events import emit
from app.storage.db import create_db_engine
from app.storage.migrate import upgrade_to_head

logger = logging.getLogger(__name__)

RESTORE_WORD: Final[str] = "RESTAURAR"
VALIDATION_KEY: Final[str] = "backups.validation"
SQLITE_MAGIC: Final[bytes] = b"SQLite format 3\x00"
_SECRET_KEY = re.compile(
    r"(?i)(token|secret|passw|passphrase|api[_-]?key|credential|clave|frase|k_audit|private)"
)
_RESTORE_STATES: Final[tuple[str, ...]] = (
    "PENDIENTE",
    "PENDIENTE_APROBACION",
    "PROGRAMADO",
    "REPROGRAMADO",
    "PROCESANDO",
)


class BackupError(AppError):
    status_code = 500
    code = "respaldo_fallido"
    message = "No se pudo completar el respaldo."


class BackupIntegrityError(AppError):
    status_code = 422
    code = "respaldo_invalido"
    message = "El respaldo no es válido."


@dataclass
class BackupContext:
    """Todo lo que el servicio necesita de la aplicación (inyectado, sin importar ``main``)."""

    factory: sessionmaker[Session]
    clock: Clock
    db_path: Path
    tmp_dir: Path
    backups_dir: Path
    protected_dirs: tuple[Path, ...] = ()
    automation: AutomationEngine | None = None
    audit_key: bytes | None = None
    session_ref: str | None = None
    #: F7-04: si existe, valida el código de 4 dígitos; ``None`` = aún no hay código en la app.
    confirmation_verifier: Callable[[str | None], bool] | None = None
    #: F-08: como el anterior pero recibe la sesión (``code, session_ref``): un código pedido en
    #: otra sesión no vale. Si existe, tiene prioridad.
    confirmation_session_verifier: Callable[[str | None, str | None], bool] | None = None
    #: Cierra las conexiones del pool tras reemplazar la base (``engine.dispose``).
    dispose_pool: Callable[[], None] = lambda: None
    #: Pausa de emergencia si no se pudo persistir la pausa tras restaurar.
    emergency_pause: Callable[[], None] = lambda: None


@dataclass(frozen=True)
class _Created:
    item: BackupItem
    path: Path
    sha256: str
    size: int


@dataclass
class _Opened:
    manifest: dict[str, Any]
    database: bytes
    settings: bytes | None
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def canonical_sql(sql: str) -> str:
    """SQL sin ruido: espacios normalizados y, en ``CREATE TABLE``, definiciones ordenadas.

    Las migraciones por lotes de Alembic pueden emitir las restricciones en orden distinto entre
    dos ejecuciones (conjuntos de Python): el orden no cambia el esquema, así que no se compara.
    """
    flat = " ".join(sql.split())
    if not flat.upper().startswith("CREATE TABLE") or "(" not in flat:
        return flat
    open_at, close_at = flat.index("("), flat.rindex(")")
    parts: list[str] = []
    depth, start, quote = 0, open_at + 1, ""
    for i in range(open_at + 1, close_at):
        ch = flat[i]
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(flat[start:i].strip())
            start = i + 1
    parts.append(flat[start:close_at].strip())
    return f"{flat[:open_at].strip()} ({' | '.join(sorted(parts))})"


def _is_secret_key(key: str) -> bool:
    return bool(_SECRET_KEY.search(key))


class BackupService:
    def __init__(self, ctx: BackupContext) -> None:
        self._ctx = ctx

    # ================================================================== listado
    def list_backups(self, page: int = 1, page_size: int = 50) -> BackupPage:
        with self._ctx.factory() as session:
            rows = list(
                session.scalars(
                    select(Backup)
                    .where(Backup.status == BackupStatus.COMPLETADO)
                    .order_by(Backup.id.desc())
                )
            )
            validation = self._validation_map(session)
        start = (page - 1) * page_size
        return BackupPage(
            items=[self._item(r, validation) for r in rows[start : start + page_size]],
            total=len(rows),
            page=page,
            page_size=page_size,
        )

    @staticmethod
    def _validation_map(session: Session) -> dict[str, Any]:
        row = session.get(Setting, VALIDATION_KEY)
        return row.value if row is not None and isinstance(row.value, dict) else {}

    @staticmethod
    def _item(row: Backup, validation: dict[str, Any]) -> BackupItem:
        moment = row.completed_at or row.created_at
        entry = validation.get(str(row.id))
        valid = entry.get("valido") if isinstance(entry, dict) else None
        return BackupItem(
            id=row.id,
            creado_en=moment.isoformat(),
            tamano_bytes=row.size_bytes or 0,
            valido=valid if isinstance(valid, bool) else None,
        )

    def last_backup_at(self) -> str | None:
        """Para ``GET /api/settings`` (``ultimo_respaldo``)."""
        with self._ctx.factory() as session:
            row = session.scalars(
                select(Backup)
                .where(Backup.status == BackupStatus.COMPLETADO)
                .order_by(Backup.id.desc())
                .limit(1)
            ).first()
            return None if row is None else (row.completed_at or row.created_at).isoformat()

    # ================================================================== creación
    def create(
        self,
        passphrase: str,
        destination: str | None = None,
        *,
        authorize_external: Callable[[], None] | None = None,
    ) -> BackupItem:
        """Respaldo manual. Las rutas de red se rechazan siempre (P-01).

        ``authorize_external`` se invoca (y puede lanzar 428) cuando el destino NO es la carpeta
        de respaldos de la app (p. ej. exige el código F7-04).
        """
        normalize_passphrase(passphrase)  # falla rápido si es débil
        directory = resolve_destination(
            destination,
            default_dir=self._ctx.backups_dir,
            allow_network=False,
            protected_dirs=self._protected(),
        )
        if authorize_external is not None and not self._is_default_dir(directory):
            authorize_external()
        return self._create_in(passphrase, directory, actor="panel").item

    def import_file(
        self, source: BinaryIO, filename: str | None, content_type: str | None
    ) -> BackupItem:
        """Importa un ``.pcbk`` externo (queda listo para restaurar con frase y código)."""
        ctx = self._ctx
        return import_backup(
            source=source,
            filename=filename,
            content_type=content_type,
            backups_dir=ctx.backups_dir,
            tmp_dir=ctx.tmp_dir,
            factory=ctx.factory,
            clock=ctx.clock,
            audit_key=ctx.audit_key,
            session_ref=ctx.session_ref,
        )

    def _is_default_dir(self, directory: Path) -> bool:
        default = self._ctx.backups_dir
        default.mkdir(parents=True, exist_ok=True)
        return os.path.normcase(str(directory)) == os.path.normcase(str(default.resolve()))

    def _protected(self) -> tuple[Path, ...]:
        db_dir = self._ctx.db_path.parent
        return (db_dir, self._ctx.tmp_dir, *self._ctx.protected_dirs)

    def _create_in(self, passphrase: str, directory: Path, *, actor: str) -> _Created:
        path = new_backup_path(directory, self._ctx.clock.now())
        tmp = self._make_tmp()
        try:
            payload = self._build_payload(tmp)
            blob = encrypt(payload, passphrase)
            self._write_new(path, blob)
            digest = sha256_hex(blob)
        except Exception as exc:
            path.unlink(missing_ok=True)
            self._record_failure(path, exc)
            if isinstance(exc, AppError):
                raise
            raise BackupError(
                "No se pudo crear el respaldo. Revise que la carpeta de destino tenga espacio "
                "y permiso de escritura."
            ) from exc
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        now = self._ctx.clock.now()
        with self._ctx.factory() as session:
            row = Backup(
                path=str(path),
                size_bytes=len(blob),
                sha256=digest,
                status=BackupStatus.COMPLETADO,
                completed_at=now,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            session.flush()
            AuditService(session, self._ctx.clock, self._ctx.audit_key).record(
                actor=actor,
                action="backup.create",
                entity_type="backups",
                entity_id=str(row.id),
                payload={"sesion": self._ctx.session_ref, "tamano": len(blob), "sha256": digest},
            )
            emit(
                session,
                self._ctx.clock,
                "respaldo_completado",
                entity_type="backups",
                entity_id=str(row.id),
            )
            session.commit()
            return _Created(self._item(row, {}), path, digest, len(blob))

    def _record_failure(self, path: Path, exc: Exception) -> None:
        try:
            now = self._ctx.clock.now()
            with self._ctx.factory() as session:
                session.add(
                    Backup(
                        path=str(path),
                        status=BackupStatus.FALLIDO,
                        error=redact_text(f"{type(exc).__name__}: {exc}")[:500],
                        created_at=now,
                        updated_at=now,
                    )
                )
                session.flush()
                emit(session, self._ctx.clock, "respaldo_fallido", dedupe=False)
                session.commit()
        except Exception:  # el aviso es secundario: no debe tapar el error original
            logger.exception("No se pudo anotar el fallo del respaldo")

    def _make_tmp(self) -> Path:
        self._ctx.tmp_dir.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix="respaldo-", dir=self._ctx.tmp_dir))

    @staticmethod
    def _write_new(path: Path, blob: bytes) -> None:
        # "xb": jamás sobrescribe (si existiera, falla)
        with open(path, "xb") as handle:
            handle.write(blob)
            handle.flush()
            os.fsync(handle.fileno())

    def _build_payload(self, tmp: Path) -> bytes:
        snapshot = tmp / "snapshot.db"
        source = sqlite3.connect(self._ctx.db_path, timeout=30)
        try:
            target = sqlite3.connect(snapshot)
            try:
                source.backup(target)  # copia consistente aunque la app esté escribiendo
            finally:
                target.close()
        finally:
            source.close()
        con = sqlite3.connect(snapshot)
        try:
            keys = [r[0] for r in con.execute("SELECT key FROM settings")]
            for key in keys:
                if _is_secret_key(key):
                    con.execute("DELETE FROM settings WHERE key = ?", (key,))
            con.commit()
            con.execute("PRAGMA journal_mode=DELETE")
            con.execute("VACUUM")
            revision = self._revision(con)
            settings = {
                key: json.loads(value) if isinstance(value, str) else value
                for key, value in con.execute("SELECT key, value FROM settings")
            }
        finally:
            con.close()
        meta = {
            "app_version": __version__,
            "creado_en": self._ctx.clock.now().isoformat(),
            "revision_esquema": revision,
            "excluye": ["secretos del Administrador de credenciales"],
        }
        entries = {
            DB_ENTRY: snapshot.read_bytes(),
            SETTINGS_ENTRY: json.dumps(settings, ensure_ascii=False, sort_keys=True).encode(
                "utf-8"
            ),
        }
        return pack(entries, meta)

    @staticmethod
    def _revision(con: sqlite3.Connection) -> str | None:
        try:
            row = con.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.Error:
            return None
        return None if row is None else str(row[0])

    # ================================================================== validación
    def _row(self, session: Session, backup_id: int) -> Backup:
        row = session.get(Backup, backup_id)
        if row is None or row.status is not BackupStatus.COMPLETADO:
            raise NotFoundError("No se encontró el respaldo.")
        return row

    def _file_of(self, row: Backup) -> Path:
        """El archivo registrado, con las mismas defensas que un destino nuevo."""
        path = Path(row.path)
        if (
            not path.is_absolute()
            or not path.name.startswith(FILE_PREFIX)
            or path.suffix != FILE_SUFFIX
        ):
            raise BackupIntegrityError("La ruta registrada del respaldo no es válida.")
        resolve_destination(
            str(path.parent),
            default_dir=self._ctx.backups_dir,
            allow_network=True,
            protected_dirs=self._protected(),
        )
        if not path.is_file() or path.is_symlink() or os.path.isjunction(path):
            raise BackupIntegrityError(
                "El archivo del respaldo no existe o no es un archivo normal."
            )
        if path.stat().st_size > MAX_FILE_BYTES:
            raise BackupIntegrityError("El archivo del respaldo es demasiado grande.")
        return path

    def validate(self, backup_id: int, passphrase: str | None = None) -> BackupValidation:
        with self._ctx.factory() as session:
            row = self._row(session, backup_id)
            expected = row.sha256
            try:
                path = self._file_of(row)
                blob = path.read_bytes()
            except (BackupIntegrityError, OSError, AppError) as exc:
                result = BackupValidation(
                    id=backup_id,
                    valido=False,
                    verificacion="huella",
                    problemas=[getattr(exc, "message", "El archivo no se puede leer.")],
                    avisos=[],
                )
                self._store_validation(session, result)
                return result
        problems: list[str] = []
        warnings: list[str] = []
        if sha256_hex(blob) != expected:
            problems.append("La huella SHA-256 del archivo no coincide con la registrada.")
        mode: Literal["huella", "completa"] = "huella"
        if passphrase is not None and not problems:
            mode = "completa"
            opened = self._open_and_check(blob, passphrase)
            problems, warnings = opened.problems, opened.warnings
        result = BackupValidation(
            id=backup_id,
            valido=not problems,
            verificacion=mode,
            problemas=problems,
            avisos=warnings,
        )
        with self._ctx.factory() as session:
            self._store_validation(session, result)
        return result

    def _store_validation(self, session: Session, result: BackupValidation) -> None:
        current = dict(self._validation_map(session))
        current[str(result.id)] = {
            "valido": result.valido,
            "en": self._ctx.clock.now().isoformat(),
            "verificacion": result.verificacion,
        }
        row = session.get(Setting, VALIDATION_KEY)
        if row is None:
            session.add(
                Setting(key=VALIDATION_KEY, value=current, description="Validación de respaldos")
            )
        else:
            row.value = current
        session.commit()

    # ------------------------------------------------------------------ comprobaciones profundas
    def _open_and_check(self, blob: bytes, passphrase: str) -> _Opened:
        try:
            manifest, entries = unpack(decrypt(blob, passphrase))
        except BackupCryptoError as exc:
            return _Opened({}, b"", None, problems=[str(exc)])
        except BackupFormatError as exc:
            return _Opened({}, b"", None, problems=[str(exc)])
        opened = _Opened(manifest, entries[DB_ENTRY], entries.get(SETTINGS_ENTRY))
        tmp = self._make_tmp()
        try:
            db_file = tmp / "restored.db"
            db_file.write_bytes(opened.database)
            self._check_database(db_file, tmp, opened)
        except Exception as exc:  # cualquier fallo al inspeccionar = respaldo no confiable
            logger.warning(
                "Fallo al inspeccionar un respaldo", extra={"tipo_error": type(exc).__name__}
            )
            opened.problems.append("No se pudo inspeccionar la base de datos del respaldo.")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return opened

    def _live_revision(self) -> str | None:
        con = sqlite3.connect(self._ctx.db_path, timeout=30)
        try:
            return self._revision(con)
        finally:
            con.close()

    def _check_database(self, db_file: Path, tmp: Path, opened: _Opened) -> None:
        problems = opened.problems
        if not opened.database.startswith(SQLITE_MAGIC):
            problems.append("El contenido no es una base de datos SQLite.")
            return
        uri = f"file:{db_file.as_posix()}?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            con.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
            con.execute("PRAGMA trusted_schema=OFF")
            integrity = [r[0] for r in con.execute("PRAGMA integrity_check")]
            if integrity != ["ok"]:
                problems.append("La comprobación de integridad de la base de datos falló.")
            if con.execute("PRAGMA foreign_key_check").fetchall():
                problems.append("La base de datos tiene referencias rotas (claves foráneas).")
            revision = self._revision(con)
            live = self._live_revision()
            if revision is None or revision != live:
                problems.append(
                    "El esquema del respaldo es de otra versión de la app "
                    f"({revision or 'desconocida'}; actual: {live or 'desconocida'}). "
                    "No se puede restaurar. Si es de antes de una actualización, solo sirve con "
                    "la versión anterior de la app: haga un respaldo nuevo ahora."
                )
                return
            self._compare_schema(con, tmp, problems)
            self._check_ranges(con, problems)
        finally:
            con.close()
        if not problems:
            self._check_audit_chain(db_file, opened.warnings)

    @staticmethod
    def _schema_rows(con: sqlite3.Connection) -> set[tuple[str, str, str, str]]:
        rows = con.execute(
            "SELECT type, name, tbl_name, COALESCE(sql, '') FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%'"
        )
        return {(str(a), str(b), str(c), canonical_sql(str(d))) for a, b, c, d in rows}

    def _compare_schema(self, con: sqlite3.Connection, tmp: Path, problems: list[str]) -> None:
        """F9-02: el esquema debe ser EXACTAMENTE el de la revisión (tablas, índices, triggers)."""
        engine = create_db_engine(tmp / "fresh.db")
        try:
            upgrade_to_head(engine)
        finally:
            engine.dispose()
        fresh = sqlite3.connect(tmp / "fresh.db")
        try:
            expected = self._schema_rows(fresh)
        finally:
            fresh.close()
        actual = self._schema_rows(con)
        if actual != expected:
            names = sorted({row[1] for row in actual ^ expected})[:8]
            problems.append(
                "El esquema de la base no coincide con el de la app (objetos distintos: "
                + ", ".join(names)
                + ")."
            )

    @staticmethod
    def _check_ranges(con: sqlite3.Connection, problems: list[str]) -> None:
        bad_priority = con.execute(
            "SELECT COUNT(*) FROM content_categories WHERE priority < 0 OR priority > 100"
        ).fetchone()[0]
        bad_budget = con.execute(
            "SELECT COUNT(*) FROM ad_budget_weeks WHERE budget_cop < 0 OR spent_cop < 0"
        ).fetchone()[0]
        if bad_priority or bad_budget:
            problems.append("Hay valores fuera de rango en prioridades o presupuesto.")
        row = con.execute("SELECT value FROM settings WHERE key = 'limites'").fetchone()
        if row is not None:
            try:
                limits = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                caps = {
                    "max_contenidos_dia": HARD_MAX_CONTENTS_PER_DAY,
                    "max_por_red_dia": HARD_MAX_PER_PLATFORM_24H,
                    "max_atrasados_al_arrancar": HARD_MAX_OVERDUE_AT_START,
                }
                for name, cap in caps.items():
                    value = limits.get(name) if isinstance(limits, dict) else None
                    if value is not None and (
                        not isinstance(value, int) or value > cap or value < 0
                    ):
                        problems.append(f"El límite «{name}» supera el máximo permitido.")
            except (ValueError, AttributeError):
                problems.append("Los límites de publicación del respaldo están corruptos.")

    def _check_audit_chain(self, db_file: Path, warnings: list[str]) -> None:
        engine = create_db_engine(db_file)
        try:
            with Session(engine) as session:
                verification = verify_chain(session, self._ctx.audit_key)
        finally:
            engine.dispose()
        if not verification.ok:
            warnings.append(
                "La cadena de auditoría del respaldo no se pudo verificar con la clave de este "
                "equipo (normal si se creó en otro equipo o si se alteró)."
            )

    # ================================================================== restauración
    def restore(
        self,
        backup_id: int,
        passphrase: str,
        confirmation: str,
        code: str | None = None,
    ) -> RestoreOut:
        if confirmation != RESTORE_WORD:
            raise ConfirmationRequiredError(
                f"Para restaurar escriba exactamente {RESTORE_WORD}. La base actual se reemplaza."
            )
        session_verifier = self._ctx.confirmation_session_verifier
        verifier = self._ctx.confirmation_verifier
        if session_verifier is not None:
            valid = session_verifier(code, self._ctx.session_ref)
        else:
            valid = verifier is None or verifier(code)
        if not valid:
            raise ConfirmationRequiredError("Falta el código de confirmación o no es correcto.")
        with self._ctx.factory() as session:
            row = self._row(session, backup_id)
            expected = row.sha256
            path = self._file_of(row)
        blob = path.read_bytes()
        if sha256_hex(blob) != expected:
            raise BackupIntegrityError(
                "La huella SHA-256 del archivo no coincide: archivo alterado."
            )
        opened = self._open_and_check(blob, passphrase)
        if opened.problems:
            raise BackupIntegrityError("El respaldo no se restauró: " + " ".join(opened.problems))
        automation = self._ctx.automation
        if automation is not None:
            automation.pause.pause(
                reason="Restauración de un respaldo en curso",
                actor="respaldo",
                automatic=True,
                session_ref=self._ctx.session_ref,
            )
        previous = self._create_in(passphrase, self._ctx.backups_dir, actor="respaldo-previo")
        tmp = self._make_tmp()
        try:
            restored = tmp / "restored.db"
            restored.write_bytes(opened.database)
            self._replace_live_database(restored)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self._ctx.dispose_pool()
        warnings = list(opened.warnings)
        previous_id, omitted = self._after_restore(
            backup_id, (path, expected, len(blob)), previous, warnings
        )
        return RestoreOut(
            restaurado=True,
            automatizacion="pausada",
            respaldo_previo_id=previous_id,
            trabajos_omitidos=omitted,
            avisos=[
                *warnings,
                "Los secretos no viajan en los respaldos: reconecte Claude, Composio y Google.",
            ],
        )

    def _replace_live_database(self, restored: Path) -> None:
        with WRITE_LOCK:
            source = sqlite3.connect(restored)
            try:
                target = sqlite3.connect(self._ctx.db_path, timeout=30)
                try:
                    source.backup(target)
                finally:
                    target.close()
            finally:
                source.close()

    def _after_restore(
        self,
        backup_id: int,
        used: tuple[Path, str | None, int],
        previous: _Created,
        warnings: list[str],
    ) -> tuple[int | None, int]:
        """Cierra la restauración sobre la base YA reemplazada. Devuelve (id previo, omitidos)."""
        ctx = self._ctx
        now = ctx.clock.now()
        omitted = 0
        previous_id: int | None = None
        try:
            with ctx.factory() as session:
                # la base restaurada no conoce estos dos archivos: se vuelven a registrar
                self._ensure_row(session, used[0], used[1], used[2], now)
                previous_id = self._ensure_row(
                    session, previous.path, previous.sha256, previous.size, now
                )
                session.commit()
        except Exception:
            logger.exception("No se pudo registrar el respaldo usado tras restaurar")
            warnings.append("No se pudo registrar el respaldo usado en la lista de respaldos.")
        try:
            self._force_safe_settings()  # F-07
        except Exception:
            logger.exception("No se pudieron forzar los ajustes seguros tras restaurar")
            ctx.emergency_pause()
            warnings.append(
                "No se pudieron forzar los ajustes seguros (modo real apagado, aprobación "
                "activa); todo quedó en pausa. Revise Conexiones antes de reanudar."
            )
        try:
            if ctx.automation is not None:
                ctx.automation.pause.pause(
                    reason="Se restauró un respaldo: revise todo y reanude manualmente",
                    actor="respaldo",
                    automatic=True,
                    session_ref=ctx.session_ref,
                )
                omitted = self._omit_overdue(ctx.automation)
            with ctx.factory() as session:
                AuditService(session, ctx.clock, ctx.audit_key).record(
                    actor="panel",
                    action="backup.restore",
                    entity_type="backups",
                    entity_id=str(backup_id),
                    payload={
                        "sesion": ctx.session_ref,
                        "respaldo_previo": previous_id,
                        "omitidos": omitted,
                    },
                )
                emit(
                    session,
                    ctx.clock,
                    "respaldo_restaurado",
                    entity_type="backups",
                    entity_id=f"{backup_id}:{now:%Y%m%d%H%M%S}",
                )
                session.commit()
        except Exception:
            logger.exception("Fallo al cerrar la restauración: se activa la pausa de emergencia")
            ctx.emergency_pause()
            warnings.append(
                "No se pudo completar el cierre de la restauración; todo quedó en pausa."
            )
        return previous_id, omitted

    def _force_safe_settings(self) -> None:
        """F-07: un respaldo nunca devuelve el modo real ni la aprobación apagada.

        Tras restaurar: modo real de TODAS las redes en simulador y aprobación por publicación
        activa (la automatización ya queda en pausa). Se audita.
        """
        ctx = self._ctx
        with ctx.factory() as session:
            for key, value, text in (
                (
                    REAL_MODE_KEY,
                    {n: {"activo": False, "activado_en": None} for n in NETWORKS},
                    "Modo real por red (ADR-024); solo lo activa el script local",
                ),
                (
                    "aprobacion_por_publicacion",
                    True,
                    "true = cada publicación exige su aprobación (ADR-021)",
                ),
            ):
                row = session.get(Setting, key)
                if row is None:
                    session.add(Setting(key=key, value=value, description=text))
                else:
                    row.value = value
            AuditService(session, ctx.clock, ctx.audit_key).record(
                actor="respaldo",
                action="backup.restore.safe_settings",
                entity_type="settings",
                entity_id=REAL_MODE_KEY,
                payload={"modo_real": "apagado en todas las redes", "aprobacion": True},
            )
            session.commit()

    @staticmethod
    def _ensure_row(
        session: Session, path: Path, sha256: str | None, size: int, now: datetime
    ) -> int:
        existing = session.scalar(select(Backup.id).where(Backup.path == str(path)))
        if existing is not None:
            return int(existing)
        row = Backup(
            path=str(path),
            size_bytes=size,
            sha256=sha256,
            status=BackupStatus.COMPLETADO,
            completed_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        session.flush()
        return row.id

    def _omit_overdue(self, automation: AutomationEngine) -> int:
        """F9-03: tras restaurar, lo vencido NO se publica: pasa a OMITIDO con su motivo."""
        now = self._ctx.clock.now()
        states = [PublishStatus(n) for n in _RESTORE_STATES if n in PublishStatus.__members__]
        with self._ctx.factory() as session:
            ids = list(
                session.scalars(
                    select(Job.id).where(
                        Job.status.in_(states),
                        Job.run_at < now - OVERDUE_GRACE,
                    )
                )
            )
        count = 0
        for job_id in ids:
            reason = "Omitido: venció mientras se restauraba un respaldo."
            try:
                automation.queue.transition(
                    job_id,
                    PublishStatus.OMITIDO,
                    event_type="restore.omit",
                    reason=reason,
                    actor="respaldo",
                    target_fields={"error_code": "omitido", "error_message": reason},
                )
                count += 1
            except AppError:
                logger.warning("No se pudo omitir un trabajo tras restaurar", extra={"job": job_id})
        return count


def is_secret_setting(key: str) -> bool:
    """¿Esta clave de ajustes se excluye del respaldo? (la usan las pruebas)"""
    return _is_secret_key(key)
