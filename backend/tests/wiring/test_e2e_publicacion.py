"""P-24: extremo a extremo SIMULADO (sin red) con TODOS los módulos conectados por ``create_app``.

Planificador elige (Drive simulado) -> adaptación (procesador multimedia real, Pillow) -> texto IA
(simulado) -> ``PENDIENTE_APROBACION`` -> aprobación por la API -> ``PROGRAMADO`` -> worker ->
``ComposioPublisher`` con ``FakeComposio`` (modo real forzado SOLO aquí, escribiendo la BD) ->
verificado -> ``PUBLICADO``. Y la variante de WhatsApp deja el paquete asistido en Drive.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.automation.engine import AutomationEngine
from app.automation.slots import SlotCalendar
from app.core.clock import FixedClock
from app.integrations.composio import constants as c
from app.integrations.composio.accounts import SelectedAccount
from app.models.config_models import Setting
from app.models.enums import Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, Post, PostTarget
from app.services.drive_catalog import DriveCatalogService
from app.services.drive_sync import DriveSyncService
from tests.composio.fake_composio import (
    API_KEY,
    FB_ACCOUNT,
    IG_ACCOUNT,
    IG_USER,
    PAGE_ID,
    FakeComposio,
)
from tests.composio.fake_drive import FakeDrive
from tests.google.helpers import F_BORD, ROOT, connect

ALL_REAL = {n: {"activo": True} for n in ("facebook", "instagram", "whatsapp", "tiktok")}


def make_jpeg() -> bytes:
    image = Image.new("RGB", (1200, 1000), (200, 40, 40))
    for x in range(0, 1200, 40):  # algo de contenido: no es un color plano
        for y in range(0, 1000, 40):
            image.paste((x % 255, y % 255, (x + y) % 255), (x, y, x + 20, y + 20))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=88)
    return buffer.getvalue()


@pytest.fixture
def started(
    app: FastAPI,
    client: TestClient,
    csrf_headers: dict[str, str],
    drive: FakeDrive,
    composio: FakeComposio,
) -> Iterator[FastAPI]:
    """App arrancada, Google «conectado» con un Drive de ejemplo y Composio con cuentas."""
    drive.files[ROOT] = {
        "id": ROOT,
        "name": "Perchas",
        "mimeType": "application/vnd.google-apps.folder",
        "parents": ["root"],
    }
    drive.add_folder(F_BORD, "01_Bordados", ROOT)
    drive.add_file("IMG000001", "gorra.jpg", F_BORD, make_jpeg(), width=1200, height=1000)
    rt = app.state.google_runtime
    connect(rt)
    asyncio.run(DriveCatalogService(rt).select_root(ROOT, actor="panel", session_ref="t"))
    asyncio.run(DriveSyncService(rt).sync(force_full=True))
    crt = app.state.composio_runtime
    crt.secrets.set(c.SECRET_API_KEY, API_KEY)
    crt.settings.select(SelectedAccount(Platform.FACEBOOK, FB_ACCOUNT, PAGE_ID, "Perchas"))
    crt.settings.select(SelectedAccount(Platform.INSTAGRAM, IG_ACCOUNT, IG_USER, "perchas"))
    # El dueño da peso a la categoría (la sincronización la crea con 0, que no se publica).
    body = {"items": [{"categoria": "bordados", "peso": 50}]}
    assert client.put("/api/priorities", json=body, headers=csrf_headers).status_code == 200
    yield app


def approvals(client: TestClient) -> dict[str, dict[str, object]]:
    items = client.get("/api/approvals").json()["items"]
    return {item["red"]: item for item in items}


def test_P24_de_la_planificacion_a_PUBLICADO_con_aprobacion_y_composio_simulado(
    started: FastAPI,
    client: TestClient,
    csrf_headers: dict[str, str],
    clock: FixedClock,
    composio: FakeComposio,
    drive: FakeDrive,
) -> None:
    engine: AutomationEngine = started.state.automation
    assert started.state.planning.facts_provider is not None  # P-16: conectado

    # 1) El planificador elige y deja todo PENDIENTE_APROBACION (franja siguiente).
    engine.plan_ahead()  # el planificador encola por sí mismo (por eso devuelve 0)
    # Modo real forzado SOLO en la prueba (la API lo impide), ANTES de aprobar (N-01: lo
    # aprobado en otro modo no vale).
    with started.state.session_factory() as s:
        s.add(Setting(key="modo_real_redes", value=ALL_REAL, description="solo prueba"))
        s.commit()
    found = approvals(client)
    assert {"facebook", "instagram", "whatsapp"} <= set(found)  # una imagen: sin TikTok
    assert all(item["estado"] == "pendiente_aprobacion" for item in found.values())

    # 2) Vista previa REAL (P-32): la copia adaptada persiste y su hash es la huella aprobada.
    fb = found["facebook"]
    preview = client.get(str(fb["archivo_url"]))
    assert preview.status_code == 200 and preview.headers["content-type"] == "image/jpeg"
    with started.state.session_factory() as s:
        post = s.get(Post, fb["post_id"])
        assert post is not None and isinstance(post.extra, dict)
        sha = post.extra["redes"]["FACEBOOK"]["adaptacion"]["sha256"]
        # P-19: cada red guarda su variante de texto.
        assert set(post.extra["variantes"]) >= {"FACEBOOK", "INSTAGRAM", "WHATSAPP"}
    assert hashlib.sha256(preview.content).hexdigest() == sha

    # 3) El dueño aprueba por la API (huella obligatoria).
    for red in ("facebook", "instagram", "whatsapp"):
        item = found[red]
        r = client.post(
            f"/api/approvals/{item['id']}/approve",
            json={"huella": item["huella"]},
            headers=csrf_headers,
        )
        assert r.status_code == 200, r.text
        assert r.json()["estado"] == "programado"
    # El paquete de WhatsApp quedó en la carpeta de Drive (P-32), no antes de aprobar.
    assert drive.uploads_done, "el paquete asistido no se subió a Drive"

    assert engine.config.real_mode(None) is True  # (modo real activado antes de aprobar, N-01)

    # 5) Llega la franja: el worker publica por Composio y verifica el ID en la red.
    with started.state.session_factory() as s:
        run_at = s.scalars(select(Job.run_at).limit(1)).one()
    clock.set(run_at + timedelta(minutes=1))
    results = engine.tick()
    assert results, "el worker no ejecutó nada"

    with started.state.session_factory() as s:
        statuses = {
            t.platform: (j.status, t.external_id, t.is_simulated)
            for j, t in s.execute(
                select(Job, PostTarget).join(PostTarget, PostTarget.id == Job.post_target_id)
            )
        }
    assert statuses[Platform.FACEBOOK][0] is S.PUBLICADO
    assert statuses[Platform.INSTAGRAM][0] is S.PUBLICADO
    assert statuses[Platform.FACEBOOK][1] and statuses[Platform.FACEBOOK][2] is False
    # WhatsApp (asistido): cerrado como «entregado para publicar a mano», sin tocar Composio.
    assert statuses[Platform.WHATSAPP][0] is S.PUBLICADO
    assert str(statuses[Platform.WHATSAPP][1]).startswith("asistido-")
    slugs = [slug for slug, _ in composio.executions]
    assert any("FACEBOOK" in s for s in slugs) and any("INSTAGRAM" in s for s in slugs)
    assert not any("WHATSAPP" in s for s in slugs)

    # 6) Lo publicado fue el TEXTO DE CADA RED (P-19/P-33) con la copia aprobada.
    with started.state.session_factory() as s:
        post = s.get(Post, fb["post_id"])
        assert post is not None and isinstance(post.extra, dict)
        fb_text = post.extra["variantes"]["FACEBOOK"]["texto"]
    sent = " ".join(str(args) for _, args in composio.executions)
    assert fb_text in sent


def test_P24_sin_aprobar_no_se_publica_nada_ni_se_llama_a_composio(
    started: FastAPI, client: TestClient, clock: FixedClock, composio: FakeComposio
) -> None:
    engine: AutomationEngine = started.state.automation
    engine.plan_ahead()
    with started.state.session_factory() as s:
        s.add(Setting(key="modo_real_redes", value=ALL_REAL, description="solo prueba"))
        s.commit()
    slot = SlotCalendar(engine.config.schedule()).next_slot_after(clock.now())
    clock.set(slot + timedelta(minutes=1))
    engine.tick()
    assert composio.executions == []
    with started.state.session_factory() as s:
        jobs = list(s.scalars(select(Job)))
    assert jobs and all(j.status is not S.PUBLICADO for j in jobs)


def test_P24_la_copia_adaptada_alterada_se_rechaza_al_publicar(
    started: FastAPI,
    client: TestClient,
    csrf_headers: dict[str, str],
    clock: FixedClock,
    composio: FakeComposio,
) -> None:
    """P-21: el hash de la copia debe coincidir con la huella aprobada, o no se publica."""
    engine: AutomationEngine = started.state.automation
    engine.plan_ahead()
    # Modo real forzado SOLO en la prueba (la API lo impide), ANTES de aprobar (N-01: lo
    # aprobado en otro modo no vale).
    with started.state.session_factory() as s:
        s.add(Setting(key="modo_real_redes", value=ALL_REAL, description="solo prueba"))
        s.commit()
    found = approvals(client)
    fb = found["facebook"]
    ok = client.post(
        f"/api/approvals/{fb['id']}/approve", json={"huella": fb["huella"]}, headers=csrf_headers
    )
    assert ok.status_code == 200
    store = started.state.media_store
    path = store.locate(fb["post_id"], Platform.FACEBOOK)
    assert path is not None
    path.write_bytes(path.read_bytes() + b"\x00")  # alguien altera la copia aprobada
    with started.state.session_factory() as s:
        run_at = s.scalars(select(Job.run_at).limit(1)).one()
    clock.set(run_at + timedelta(minutes=1))
    engine.tick()
    assert composio.executions == []  # nada llegó a Composio
    with started.state.session_factory() as s:
        job = s.scalars(select(Job).where(Job.id == fb["id"])).one()
        assert job.status is S.FALLIDO, job.status  # se intentó y se rechazó: no se publicó
