"""ADR-025: un respaldo creado ANTES de la migración 0009 no se restaura y el aviso es claro."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest
from fastapi import FastAPI

from app.backups.container import DB_ENTRY, pack, unpack
from app.backups.crypto import decrypt, encrypt
from app.backups.service import BackupContext, BackupIntegrityError, BackupService
from app.core.clock import FixedClock
from app.core.config import Settings
from app.models.ai_analytics import Backup
from tests.fuentes.conftest import START

PASS = "frase de paso del respaldo anterior 2027"
TABLAS_0009 = ("fuentes_publicaciones", "fuentes_lecturas", "fuentes_autorizadas")


@pytest.fixture
def ctx(app: FastAPI, client: object, settings: Settings) -> BackupContext:
    return BackupContext(
        factory=app.state.session_factory,
        clock=FixedClock(START),
        db_path=settings.db_path,
        tmp_dir=settings.tmp_dir,
        backups_dir=settings.backups_dir,
        protected_dirs=(settings.logs_dir, settings.run_dir),
        automation=app.state.automation,
        dispose_pool=app.state.engine.dispose,
    )


def _convertir_a_pre_0009(ctx: BackupContext, backup_id: int) -> None:
    """Deja la base del respaldo tal como estaba en la revisión 0008 y lo vuelve a sellar."""
    with ctx.factory() as session:
        row = session.get(Backup, backup_id)
        assert row is not None
        path = Path(row.path)
    manifest, entries = unpack(decrypt(path.read_bytes(), PASS))
    tmp = path.parent / "pre0009.db"
    tmp.write_bytes(entries[DB_ENTRY])
    con = sqlite3.connect(tmp)
    try:
        for tabla in TABLAS_0009:
            con.execute(f"DROP TABLE {tabla}")
        con.execute("UPDATE alembic_version SET version_num='0008'")
        con.commit()
    finally:
        con.close()
    entries[DB_ENTRY] = tmp.read_bytes()
    tmp.unlink()
    meta = {k: v for k, v in manifest.items() if k not in ("entradas", "formato")}
    blob = encrypt(pack(entries, meta), PASS)
    path.write_bytes(blob)
    with ctx.factory() as session:
        row = session.get(Backup, backup_id)
        assert row is not None
        row.sha256 = hashlib.sha256(blob).hexdigest()
        session.commit()


def test_respaldo_anterior_a_0009_se_rechaza_con_aviso_claro_y_no_toca_nada(
    ctx: BackupContext,
) -> None:
    backups = BackupService(ctx)
    item = backups.create(PASS)
    _convertir_a_pre_0009(ctx, item.id)

    result = backups.validate(item.id, PASS)
    texto = " ".join(result.problemas)
    assert result.valido is False
    # La versión «actual» nombrada es la revisión real de la base viva (la última migración).
    actual = backups._live_revision()
    assert actual is not None and actual != "0008"
    assert "otra versión" in texto and "0008" in texto and f"actual: {actual})" in texto
    assert "haga un respaldo nuevo" in texto
    assert "No se puede restaurar" in texto

    with pytest.raises(BackupIntegrityError):
        backups.restore(item.id, PASS, "RESTAURAR")
    # La base viva conserva las tablas nuevas.
    con = sqlite3.connect(ctx.db_path)
    try:
        nombres = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()
    assert set(TABLAS_0009) <= nombres
