"""Respaldo -> restauración: cifrado, integridad, destino seguro y modo seguro (C-08, F9-01..04)."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.backups.container import DB_ENTRY, SETTINGS_ENTRY, pack, unpack
from app.backups.crypto import decrypt, encrypt
from app.backups.destination import new_backup_path, resolve_destination
from app.backups.service import (
    BackupContext,
    BackupError,
    BackupIntegrityError,
    BackupService,
    is_secret_setting,
)
from app.core.clock import FixedClock
from app.core.config import Settings
from app.core.errors import ConfirmationRequiredError, ValidationAppError
from app.models.ai_analytics import Backup, Notification
from app.models.config_models import Setting
from app.models.content import ContentCategory
from app.models.enums import PublishStatus
from app.models.publishing import Job
from tests.analytics.helpers import NOW

PASS = "mi frase de paso del respaldo 2026"
MARKER = "CATEGORIA-MARCADOR-ANTES"
FAKE_TOKEN = "".join(["gh", "p_", "FAKE" * 9])  # armado en la prueba: no es un secreto real


@pytest.fixture
def ctx(app: FastAPI, client: object, clock: FixedClock, settings: Settings) -> BackupContext:
    return BackupContext(
        factory=app.state.session_factory,
        clock=clock,
        db_path=settings.db_path,
        tmp_dir=settings.tmp_dir,
        backups_dir=settings.backups_dir,
        protected_dirs=(settings.logs_dir, settings.run_dir),
        automation=app.state.automation,
        dispose_pool=app.state.engine.dispose,
    )


@pytest.fixture
def backups(ctx: BackupContext) -> BackupService:
    return BackupService(ctx)


def _categories(factory: sessionmaker[Session]) -> set[str]:
    with factory() as session:
        return set(session.scalars(select(ContentCategory.name)))


def _seed(factory: sessionmaker[Session]) -> None:
    with factory() as session:
        session.add(ContentCategory(name=MARKER, slug="marcador", priority=40))
        session.add(Setting(key="composio_api_key", value="FAKE-valor-que-no-viaja"))
        session.add(Setting(key="clave_de_ejemplo", value={"x": "token-oculto-777"}))
        session.add(Setting(key="ajuste_normal", value={"visible": True}))
        session.commit()


def _file(ctx: BackupContext, backup_id: int) -> Path:
    with ctx.factory() as session:
        row = session.get(Backup, backup_id)
        assert row is not None
        return Path(row.path)


def _rewrite_backup(
    ctx: BackupContext, backup_id: int, mutate: object, *, fix_manifest: bool = True
) -> None:
    """Abre el respaldo con la frase correcta, altera su BASE y lo vuelve a sellar."""
    path = _file(ctx, backup_id)
    manifest, entries = unpack(decrypt(path.read_bytes(), PASS))
    tmp = path.parent / "mutar.db"
    tmp.write_bytes(entries[DB_ENTRY])
    con = sqlite3.connect(tmp)
    try:
        mutate(con)  # type: ignore[operator]
        con.commit()
    finally:
        con.close()
    entries[DB_ENTRY] = tmp.read_bytes()
    tmp.unlink()
    meta = {k: v for k, v in manifest.items() if k not in ("entradas", "formato")}
    blob = encrypt(pack(entries, meta), PASS)
    path.write_bytes(blob)
    import hashlib

    with ctx.factory() as session:
        row = session.get(Backup, backup_id)
        assert row is not None
        row.sha256 = hashlib.sha256(blob).hexdigest()  # el archivo "nuevo" es coherente
        session.commit()


# ------------------------------------------------------------------ ida y vuelta
def test_respaldo_y_restauracion_ida_y_vuelta_en_modo_seguro(
    backups: BackupService, ctx: BackupContext, app: FastAPI
) -> None:
    _seed(ctx.factory)
    stale = NOW - timedelta(hours=3)
    with ctx.factory() as session:
        session.add(
            Job(
                job_type="PUBLICAR",  # type: ignore[arg-type]
                status=PublishStatus.PROGRAMADO,
                idempotency_key="vencido-1",
                run_at=stale,
            )
        )
        session.commit()
    item = backups.create(PASS)
    assert item.tamano_bytes > 0 and item.id == backups.list_backups().items[0].id

    with ctx.factory() as session:  # cambios POSTERIORES al respaldo
        session.execute(text("DELETE FROM content_categories"))
        session.add(ContentCategory(name="CATEGORIA-NUEVA", slug="nueva", priority=1))
        session.commit()
    assert MARKER not in _categories(ctx.factory)

    result = backups.restore(item.id, PASS, "RESTAURAR")

    assert result.restaurado and result.automatizacion == "pausada"
    assert _categories(ctx.factory) == {MARKER}  # volvió al estado del respaldo
    # F9-03: la automatización queda en pausa y lo vencido pasa a OMITIDO
    assert app.state.automation.pause.check().paused is True
    assert result.trabajos_omitidos == 1
    with ctx.factory() as session:
        job = session.scalars(select(Job).where(Job.idempotency_key == "vencido-1")).one()
        assert job.status is PublishStatus.OMITIDO
        assert any(
            "restaur" in (n.title + n.message).lower()
            for n in session.scalars(select(Notification))
        )
        # el respaldo usado y el previo automático siguen en la lista
        ids = {r.id for r in session.scalars(select(Backup))}
    assert result.respaldo_previo_id in ids
    assert any("reconecte" in a.lower() for a in result.avisos)
    # el respaldo previo existe en disco y conserva el estado ANTERIOR a restaurar
    with ctx.factory() as session:
        previous = session.get(Backup, result.respaldo_previo_id)
        assert previous is not None and Path(previous.path).is_file()
    deep = backups.validate(result.respaldo_previo_id, PASS)  # type: ignore[arg-type]
    assert deep.valido, deep.problemas


def test_el_respaldo_no_contiene_secretos_ni_nada_en_claro(
    backups: BackupService, ctx: BackupContext
) -> None:
    _seed(ctx.factory)
    item = backups.create(PASS)
    blob = _file(ctx, item.id).read_bytes()
    for needle in (b"SQLite format 3", MARKER.encode(), PASS.encode(), b"ajuste_normal"):
        assert needle not in blob  # F9-01: cifrado, nada en claro
    manifest, entries = unpack(decrypt(blob, PASS))
    everything = entries[DB_ENTRY] + entries[SETTINGS_ENTRY]
    for secret in (b"FAKE-valor-que-no-viaja", b"token-oculto-777", b"composio_api_key"):
        assert secret not in everything  # los secretos NO viajan: hay que reconectar
    assert b"ajuste_normal" in entries[SETTINGS_ENTRY]  # los ajustes normales sí
    assert manifest["excluye"] and manifest["revision_esquema"]
    assert is_secret_setting("composio_api_key") and not is_secret_setting("horarios")


def test_frase_incorrecta_no_toca_nada(backups: BackupService, ctx: BackupContext) -> None:
    _seed(ctx.factory)
    item = backups.create(PASS)
    with ctx.factory() as session:
        session.execute(text("DELETE FROM content_categories"))
        session.commit()
    result = backups.validate(item.id, "esta no es la frase correcta")
    assert result.valido is False and "frase de paso" in result.problemas[0]
    with pytest.raises(BackupIntegrityError):
        backups.restore(item.id, "esta no es la frase correcta", "RESTAURAR")
    assert _categories(ctx.factory) == set()  # la base actual no se modificó
    assert backups.validate(item.id, PASS).valido is True


def test_archivo_manipulado_se_detecta_por_la_huella(
    backups: BackupService, ctx: BackupContext
) -> None:
    item = backups.create(PASS)
    path = _file(ctx, item.id)
    raw = bytearray(path.read_bytes())
    raw[len(raw) // 2] ^= 0x01
    path.write_bytes(bytes(raw))
    result = backups.validate(item.id)  # sin frase: solo huella
    assert result.valido is False and result.verificacion == "huella"
    assert "SHA-256" in result.problemas[0]
    assert backups.list_backups().items[0].valido is False
    with pytest.raises(BackupIntegrityError, match="SHA-256"):
        backups.restore(item.id, PASS, "RESTAURAR")


def test_manifiesto_con_huella_distinta_se_detecta(
    backups: BackupService, ctx: BackupContext
) -> None:
    item = backups.create(PASS)
    path = _file(ctx, item.id)
    # alguien con la frase altera el contenido pero deja el manifiesto viejo
    payload = bytearray(decrypt(path.read_bytes(), PASS))
    payload[-5] ^= 0xFF
    blob = encrypt(bytes(payload), PASS)
    path.write_bytes(blob)
    import hashlib

    with ctx.factory() as session:
        row = session.get(Backup, item.id)
        assert row is not None
        row.sha256 = hashlib.sha256(blob).hexdigest()
        session.commit()
    result = backups.validate(item.id, PASS)
    assert result.valido is False and "SHA-256" in " ".join(result.problemas)


def test_esquema_distinto_o_trigger_eliminado_se_rechaza(
    backups: BackupService, ctx: BackupContext
) -> None:
    _seed(ctx.factory)
    extra = backups.create(PASS)
    _rewrite_backup(ctx, extra.id, lambda con: con.execute("CREATE TABLE intruso (x INTEGER)"))
    bad = backups.validate(extra.id, PASS)
    assert bad.valido is False and "intruso" in " ".join(bad.problemas)

    trigger = backups.create(PASS)
    _rewrite_backup(
        ctx, trigger.id, lambda con: con.execute("DROP TRIGGER trg_audit_events_no_update")
    )
    bad = backups.validate(trigger.id, PASS)
    assert bad.valido is False and "trg_audit_events_no_update" in " ".join(bad.problemas)
    with pytest.raises(BackupIntegrityError):
        backups.restore(trigger.id, PASS, "RESTAURAR")
    assert MARKER in _categories(ctx.factory)  # nada cambió


def test_version_de_esquema_distinta_no_se_restaura(
    backups: BackupService, ctx: BackupContext
) -> None:
    item = backups.create(PASS)
    _rewrite_backup(
        ctx, item.id, lambda con: con.execute("UPDATE alembic_version SET version_num='0001'")
    )
    result = backups.validate(item.id, PASS)
    assert result.valido is False and "otra versión" in " ".join(result.problemas)


def test_valores_fuera_de_rango_y_limites_inflados_se_rechazan(
    backups: BackupService, ctx: BackupContext
) -> None:
    _seed(ctx.factory)
    item = backups.create(PASS)

    def inflate(con: sqlite3.Connection) -> None:
        con.execute("UPDATE content_categories SET priority = 900")
        con.execute(
            "INSERT OR REPLACE INTO settings(key, value, created_at, updated_at) "
            "VALUES ('limites', '{\"max_contenidos_dia\": 50}', '2026-12-02', '2026-12-02')"
        )

    _rewrite_backup(ctx, item.id, inflate)
    problems = " ".join(backups.validate(item.id, PASS).problemas)
    assert "fuera de rango" in problems and "max_contenidos_dia" in problems


def test_base_corrupta_dentro_del_respaldo(backups: BackupService, ctx: BackupContext) -> None:
    item = backups.create(PASS)
    path = _file(ctx, item.id)
    manifest, entries = unpack(decrypt(path.read_bytes(), PASS))
    broken = bytearray(entries[DB_ENTRY])
    for i in range(8192, min(len(broken), 8192 + 4096)):
        broken[i] = 0xAB
    entries[DB_ENTRY] = bytes(broken)
    meta = {k: v for k, v in manifest.items() if k not in ("entradas", "formato")}
    blob = encrypt(pack(entries, meta), PASS)
    path.write_bytes(blob)
    import hashlib

    with ctx.factory() as session:
        row = session.get(Backup, item.id)
        assert row is not None
        row.sha256 = hashlib.sha256(blob).hexdigest()
        session.commit()
    assert backups.validate(item.id, PASS).valido is False


def test_archivo_sqlite_falso_no_se_acepta(backups: BackupService, ctx: BackupContext) -> None:
    item = backups.create(PASS)
    path = _file(ctx, item.id)
    manifest, _ = unpack(decrypt(path.read_bytes(), PASS))
    meta = {k: v for k, v in manifest.items() if k not in ("entradas", "formato")}
    blob = encrypt(pack({DB_ENTRY: b"MZ no soy una base de datos"}, meta), PASS)
    path.write_bytes(blob)
    import hashlib

    with ctx.factory() as session:
        row = session.get(Backup, item.id)
        assert row is not None
        row.sha256 = hashlib.sha256(blob).hexdigest()
        session.commit()
    assert "no es una base" in " ".join(backups.validate(item.id, PASS).problemas)


# ------------------------------------------------------------------ confirmación
def test_restaurar_exige_la_palabra_y_el_codigo_si_existe(
    backups: BackupService, ctx: BackupContext
) -> None:
    item = backups.create(PASS)
    for wrong in ("restaurar", "", "SI", "RESTAURAR "):
        with pytest.raises(ConfirmationRequiredError):
            backups.restore(item.id, PASS, wrong)
    ctx.confirmation_verifier = lambda code: code == "4821"  # F7-04 cuando exista
    with pytest.raises(ConfirmationRequiredError):
        backups.restore(item.id, PASS, "RESTAURAR")
    with pytest.raises(ConfirmationRequiredError):
        backups.restore(item.id, PASS, "RESTAURAR", "0000")
    assert backups.restore(item.id, PASS, "RESTAURAR", "4821").restaurado


# ------------------------------------------------------------------ destino y archivos
def test_los_nombres_los_genera_la_app_y_nunca_se_sobrescribe(
    backups: BackupService, ctx: BackupContext, tmp_path: Path
) -> None:
    first = backups.create(PASS)
    second = backups.create(PASS)  # mismo segundo: nombre distinto por el sufijo aleatorio
    assert _file(ctx, first.id) != _file(ctx, second.id)
    path = new_backup_path(tmp_path, ctx.clock.now())
    path.write_bytes(b"x")
    with pytest.raises(FileExistsError):
        BackupService._write_new(path, b"y")
    assert path.read_bytes() == b"x"


def test_destino_elegido_por_el_dueno(
    backups: BackupService, ctx: BackupContext, tmp_path: Path
) -> None:
    usb = tmp_path / "usb-respaldos"
    usb.mkdir()
    item = backups.create(PASS, str(usb))
    assert _file(ctx, item.id).parent == usb.resolve()
    assert backups.validate(item.id, PASS).valido


@pytest.mark.skipif(sys.platform != "win32", reason="rutas de Windows")
@pytest.mark.parametrize(
    "dangerous",
    [
        "C:\\Windows",
        "C:\\Windows\\System32",
        "C:\\Windows\\System32\\config",
        "C:\\Program Files",
        "C:\\Program Files (x86)",
        "C:\\ProgramData",
        "C:\\",
        "relativa\\carpeta",
        "..\\..\\Windows",
        "C:\\Users\\..\\Windows",
        "\\\\servidor\\compartida",
        "\\\\?\\C:\\Windows",
        "\\\\.\\PhysicalDrive0",
        "C:\\Users\\ADMIN\\archivo.txt:flujo",
        "C:\\carpeta\\NUL",
        "C:\\carpeta con punto.",
        "C:\\no\\existe\\jamas",
    ],
)
def test_destinos_peligrosos_se_rechazan(backups: BackupService, dangerous: str) -> None:
    with pytest.raises(ValidationAppError):
        backups.create(PASS, dangerous)


@pytest.mark.skipif(sys.platform != "win32", reason="rutas de Windows")
def test_destino_en_carpetas_internas_de_la_app_o_archivos_o_nul(
    backups: BackupService, ctx: BackupContext, tmp_path: Path
) -> None:
    for internal in (ctx.db_path.parent, ctx.tmp_dir, ctx.protected_dirs[0]):
        with pytest.raises(ValidationAppError):
            backups.create(PASS, str(internal))
    a_file = tmp_path / "archivo.txt"
    a_file.write_text("x")
    with pytest.raises(ValidationAppError):
        backups.create(PASS, str(a_file))
    with pytest.raises(ValidationAppError):
        backups.create(PASS, "C:\\Users\\ADMIN\x00\\x")


def test_red_unc_solo_con_confirmacion_explicita(tmp_path: Path) -> None:
    with pytest.raises(ValidationAppError, match="carpetas de red"):
        resolve_destination("\\\\servidor\\carpeta", default_dir=tmp_path)
    with pytest.raises(ValidationAppError):  # confirmada, pero no existe/ no se alcanza
        resolve_destination(
            "\\\\servidor-inexistente-9\\carpeta", default_dir=tmp_path, allow_network=True
        )


@pytest.mark.skipif(sys.platform != "win32", reason="uniones de NTFS")
def test_enlaces_y_uniones_no_se_aceptan_como_destino(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "enlace"
    made = subprocess.run(  # noqa: S603
        [os.environ.get("COMSPEC", "cmd.exe"), "/c", "mklink", "/J", str(link), str(real)],
        capture_output=True,
        check=False,
    )
    if made.returncode != 0:
        pytest.skip("no se pudo crear la unión")
    with pytest.raises(ValidationAppError):
        resolve_destination(str(link), default_dir=tmp_path)


def test_ruta_registrada_manipulada_no_se_lee(backups: BackupService, ctx: BackupContext) -> None:
    item = backups.create(PASS)
    with ctx.factory() as session:
        row = session.get(Backup, item.id)
        assert row is not None
        row.path = "C:\\Windows\\win.ini"
        session.commit()
    result = backups.validate(item.id, PASS)
    assert result.valido is False
    with pytest.raises(BackupIntegrityError):
        backups.restore(item.id, PASS, "RESTAURAR")


def test_frase_debil_o_destino_ilegible_no_dejan_basura(
    backups: BackupService, ctx: BackupContext
) -> None:
    with pytest.raises(ValidationAppError):
        backups.create("corta")
    assert backups.list_backups().total == 0
    assert not list(ctx.tmp_dir.glob("respaldo-*"))  # el directorio temporal se borra siempre


def test_fallo_al_escribir_se_registra_sin_secretos_y_avisa(
    backups: BackupService, ctx: BackupContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(path: Path, blob: bytes) -> None:
        raise OSError("disco lleno token=" + FAKE_TOKEN)

    monkeypatch.setattr(BackupService, "_write_new", staticmethod(boom))
    with pytest.raises(BackupError):
        backups.create(PASS)
    with ctx.factory() as session:
        failed = session.scalars(select(Backup)).one()
        assert failed.status.value == "FALLIDO" and FAKE_TOKEN not in (failed.error or "")
        assert any(
            "No se pudo crear el respaldo" in n.title for n in session.scalars(select(Notification))
        )
    assert backups.list_backups().total == 0  # un intento fallido no es un respaldo
    assert not list(ctx.tmp_dir.glob("respaldo-*"))


def test_respaldo_consistente_aunque_la_base_este_en_uso(
    backups: BackupService, ctx: BackupContext
) -> None:
    """La copia usa la API de backup de SQLite: sirve con otra conexión leyendo la base."""
    _seed(ctx.factory)
    reader = sqlite3.connect(ctx.db_path, timeout=30)
    try:
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM content_categories").fetchall()
        item = backups.create(PASS)
        manifest, entries = unpack(decrypt(_file(ctx, item.id).read_bytes(), PASS))
        assert manifest["revision_esquema"]
        assert MARKER.encode() in entries[DB_ENTRY]
    finally:
        reader.rollback()
        reader.close()
