"""De extremo a extremo: lectura, descarga, adaptación, Drive, texto y cola de aprobación."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.audit import verify_chain
from app.fuentes import constants as k
from app.fuentes.runtime import FuentesRuntime
from app.fuentes.service import RegisterRequest
from app.integrations.composio import constants as c
from app.models.enums import Platform
from app.models.fuentes import FuenteAutorizada, FuenteLectura, FuentePublicacion
from app.models.publishing import Job, Post, PostTarget
from tests.composio.fake_drive import FakeDrive
from tests.fuentes.conftest import START
from tests.fuentes.fakes import CDN_HOST, FakeCdn, FakeScrape, ig_item, make_jpeg

YESTERDAY = int((START - timedelta(days=1)).timestamp())
IG_TOOL = c.SC_IG_POSTS
PRIVATE_TEXT = "Texto privado del original que no debe quedar"


def _publish_feed(composio: FakeScrape, cdn: FakeCdn, *codes: str) -> None:
    items = []
    for number, code in enumerate(codes):
        items.append(
            ig_item(code, ts=YESTERDAY - number, text=PRIVATE_TEXT, color=40 + number * 30)
        )
        cdn.files[f"/v/{code}.jpg"] = (200, make_jpeg(40 + number * 30))
    composio.responses[IG_TOOL] = {"items": items}


def _pubs(ready: FuentesRuntime) -> list[FuentePublicacion]:
    with ready.app.state.session_factory() as session:
        return list(session.scalars(select(FuentePublicacion).order_by(FuentePublicacion.id)))


def test_de_la_lectura_a_la_cola_de_aprobacion(
    ready: FuentesRuntime,
    client: TestClient,
    register: Callable[..., Any],
    composio: FakeScrape,
    cdn: FakeCdn,
    drive: FakeDrive,
) -> None:
    assert register().status_code == 201
    _publish_feed(composio, cdn, "C1")

    summary = ready.runner.run_daily()

    assert summary.ran and summary.pieces_queued == 1, summary
    (pub,) = _pubs(ready)
    assert pub.estado == k.PUB_QUEUED
    assert pub.texto_origen is None and pub.post_id is not None  # texto de origen a NULL
    assert "http" not in json.dumps(pub.meta)  # sin URL de CDN
    with ready.app.state.session_factory() as session:
        post = session.get(Post, pub.post_id)
        assert post is not None and post.media_id is None
        extra = json.dumps(post.extra)
        for secret in ("ana.gomez", "Ana Gómez", PRIVATE_TEXT, CDN_HOST):
            assert secret not in extra
        assert post.extra is not None and post.extra["origen"] == "fuente_autorizada"
        targets = list(session.scalars(select(PostTarget).where(PostTarget.post_id == post.id)))
        assert {t.platform for t in targets} == {Platform.INSTAGRAM, Platform.FACEBOOK}
        jobs = list(session.scalars(select(Job)))
        assert jobs and all(j.status.value == "PENDIENTE_APROBACION" for j in jobs)
        assert all(j.payload and j.payload["fuente"]["id"] for j in jobs)
        # La copia adaptada se localiza por la huella (vista previa y publicación).
        assert ready.media_store.locate(post.id, Platform.INSTAGRAM) is not None
    # «Por aprobar» la muestra.
    assert client.get("/api/approvals").json()["items"]
    # Drive: <raíz>/Fuentes autorizadas/<red - cuenta>/AAAA-MM/
    names = {f["name"] for f in drive.files.values()}
    assert {"Fuentes autorizadas", "Instagram - ana.gomez", "2027-02"} <= names
    uploaded = [
        f for f in drive.files.values() if (f.get("appProperties") or {}).get("perchas_fuente")
    ]
    assert len(uploaded) == 1 and uploaded[0]["name"].startswith("2027-02-14 Instagram ")
    # Auditoría íntegra.
    with ready.app.state.session_factory() as session:
        assert verify_chain(session, ready.app.state.audit_key).ok
    # Cierre: una sola notificación INFO.
    with ready.app.state.session_factory() as session:
        from app.models.ai_analytics import Notification

        titles = [n.title for n in session.scalars(select(Notification))]
        assert titles.count("Piezas de fuentes autorizadas por aprobar") == 1


def test_la_misma_publicacion_nunca_se_repite(
    ready: FuentesRuntime,
    register: Callable[..., Any],
    composio: FakeScrape,
    cdn: FakeCdn,
) -> None:
    assert register().status_code == 201
    _publish_feed(composio, cdn, "C1")
    ready.runner.run_daily()
    # Otro día: se vuelve a leer la misma publicación.
    ready.app.state.clock.advance(timedelta(days=1))
    ready.runner.run_daily()
    assert len(_pubs(ready)) == 1
    with ready.app.state.session_factory() as session:
        assert len(list(session.scalars(select(Post)))) == 1
    # Quitar la fuente y volver a crearla tampoco repite piezas (el reloj ya avanzó: sin API).
    ready.service.remove(1, retirar_pendientes=True, session_ref=None)
    ready.service.register(
        RegisterRequest("INSTAGRAM", "@ana.gomez", "Ana Gómez", "bordados", None, 30),
        session_ref=None,
    )
    ready.app.state.clock.advance(timedelta(days=1))
    ready.runner.run_daily()
    assert len(_pubs(ready)) == 1
    with ready.app.state.session_factory() as session:
        assert len(list(session.scalars(select(Post)))) == 1


def test_publicaciones_anteriores_a_importar_desde_no_se_procesan(
    ready: FuentesRuntime, register: Callable[..., Any], composio: FakeScrape, cdn: FakeCdn
) -> None:
    assert register(importar_desde_dias=0).status_code == 201
    _publish_feed(composio, cdn, "C1")  # publicada ayer: anterior al alta
    ready.runner.run_daily()
    (pub,) = _pubs(ready)
    assert pub.estado == k.PUB_OLD and pub.texto_origen is None
    assert not cdn.requests  # ni siquiera se descargó


def test_tope_de_piezas_por_dia_y_por_fuente(
    ready: FuentesRuntime, register: Callable[..., Any], composio: FakeScrape, cdn: FakeCdn
) -> None:
    assert register().status_code == 201
    _publish_feed(composio, cdn, "C1", "C2", "C3", "C4")
    summary = ready.runner.run_daily()
    assert summary.pieces_queued == 2  # max_piezas_por_dia = 2
    estados = sorted(p.estado for p in _pubs(ready))
    assert estados == ["DETECTADA", "DETECTADA", "EN_COLA", "EN_COLA"]


def test_url_caducada_se_reintenta_si_la_publicacion_vuelve_a_aparecer(
    ready: FuentesRuntime, register: Callable[..., Any], composio: FakeScrape, cdn: FakeCdn
) -> None:
    assert register().status_code == 201
    _publish_feed(composio, cdn, "C1")
    cdn.files["/v/C1.jpg"] = (403, b"")
    ready.runner.run_daily()
    (pub,) = _pubs(ready)
    assert pub.estado == k.PUB_ERROR and pub.intentos == 1
    cdn.files["/v/C1.jpg"] = (200, make_jpeg())
    ready.app.state.clock.advance(timedelta(days=1))
    ready.runner.run_daily()
    (pub,) = _pubs(ready)
    assert pub.estado == "EN_COLA"


def test_archivo_no_valido_y_repetido_se_descartan(
    ready: FuentesRuntime, register: Callable[..., Any], composio: FakeScrape, cdn: FakeCdn
) -> None:
    assert register().status_code == 201
    _publish_feed(composio, cdn, "C1", "C2")
    cdn.files["/v/C2.jpg"] = (200, make_jpeg(40))  # mismos bytes que C1
    ready.runner.run_daily()
    estados = {p.id_origen: (p.estado, p.codigo_motivo) for p in _pubs(ready)}
    assert estados["C1"][0] == "EN_COLA"
    assert estados["C2"] == ("DESCARTADA", "repetida")


def test_texto_rechazado_por_el_guardian_descarta_la_pieza(
    ready: FuentesRuntime,
    register: Callable[..., Any],
    composio: FakeScrape,
    cdn: FakeCdn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.fuentes.no_copy import NoCopyGuard

    monkeypatch.setattr(NoCopyGuard, "check", lambda self, text, original, banned=(): "copia")
    assert register().status_code == 201
    _publish_feed(composio, cdn, "C1")
    summary = ready.runner.run_daily()
    (pub,) = _pubs(ready)
    assert summary.pieces_queued == 0
    assert (pub.estado, pub.codigo_motivo) == ("DESCARTADA", "texto_rechazado")
    assert pub.post_id is None  # nunca llegó a la cola


def test_lectura_sin_conexion_no_llama_a_ninguna_herramienta_de_pago(
    ready: FuentesRuntime, register: Callable[..., Any], composio: FakeScrape
) -> None:
    assert register().status_code == 201
    composio.accounts = [a for a in composio.accounts if a["toolkit"]["slug"] != "scrapecreators"]
    ready.status.get(force=True)
    ready.app.state.clock.advance(timedelta(minutes=11))
    summary = ready.runner.run_daily()
    assert summary.stopped
    assert not [r for r in composio.composio_requests() if "/tools/execute/" in r.url.path]
    with ready.app.state.session_factory() as session:
        assert not list(session.scalars(select(FuenteLectura)))


def test_saldo_agotado_pausa_el_resto_del_mes(
    ready: FuentesRuntime, register: Callable[..., Any], composio: FakeScrape, cdn: FakeCdn
) -> None:
    assert register().status_code == 201
    composio.fault(IG_TOOL, "status_before", status=402)
    ready.runner.run_daily()
    assert ready.budget.status().pausado
    assert ready.status.peek().estado == "SALDO_AGOTADO"
    again = ready.runner.run_daily()
    assert again.stopped
    assert composio.count(IG_TOOL) == 0 and len(composio.composio_requests()) > 0


def test_tres_errores_seguidos_pausan_la_fuente(
    ready: FuentesRuntime,
    register: Callable[..., Any],
    composio: FakeScrape,
) -> None:
    assert register().status_code == 201
    for _ in range(3):
        composio.fault(IG_TOOL, "fail200", error="User not found")
        ready.runner.run_daily()
        ready.app.state.clock.advance(timedelta(days=1))
    with ready.app.state.session_factory() as session:
        row = session.get(FuenteAutorizada, 1)
        assert row is not None and row.estado == "PAUSADA" and "3 veces" in (row.motivo_pausa or "")


def test_formato_desconocido_avisa_y_no_crea_piezas(
    ready: FuentesRuntime, register: Callable[..., Any], composio: FakeScrape
) -> None:
    assert register().status_code == 201
    composio.responses[IG_TOOL] = {"algo": "raro"}
    summary = ready.runner.run_daily()
    assert summary.pieces_queued == 0 and not _pubs(ready)
    from app.models.ai_analytics import Notification

    with ready.app.state.session_factory() as session:
        assert any("formato" in n.title for n in session.scalars(select(Notification)))
