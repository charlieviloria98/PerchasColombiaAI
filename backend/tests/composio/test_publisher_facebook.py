"""``ComposioPublisher`` de Facebook: éxito, errores, ambiguo y resolución por logs y red."""

from __future__ import annotations

import json
import logging
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.clock import FixedClock
from app.integrations.base import (
    AmbiguousPublishError,
    PermanentPublishError,
    RateLimitedError,
    RealPublishingDisabled,
    RemoteState,
    TransientPublishError,
)
from app.integrations.composio.publisher import ComposioPublisher
from app.integrations.composio.runtime import ComposioRuntime
from app.integrations.composio.state import PubState
from app.models.ai_analytics import Notification
from app.models.audit import AuditEvent
from app.models.config_models import Setting
from app.models.enums import Platform
from tests.composio.conftest import StubMedia, make_runtime, request_for
from tests.composio.fake_composio import API_KEY, FakeComposio

PHOTO = "FACEBOOK_CREATE_PHOTO_POST"
GET = "FACEBOOK_GET_POST"
REQ = request_for()


def notes(rt: ComposioRuntime) -> list[Notification]:
    with rt.session_factory() as session:
        return list(session.scalars(select(Notification)))


def test_foto_publicada_y_verificada(
    fb: ComposioPublisher, rt: ComposioRuntime, fake: FakeComposio
) -> None:
    container = fb.create_container(REQ)
    assert container.container_id.startswith("FB-") and not container.simulated
    result = fb.publish(REQ)
    assert not result.simulated and result.label == "COMPOSIO"
    assert result.external_id in fake.posts
    # primero se publica, luego se VERIFICA el ID en la red antes de devolver "publicado"
    assert [s for s, _ in fake.executions] == [PHOTO, GET]
    args = fake.calls(PHOTO)[0]
    assert args["page_id"] == "100000000000001"
    assert args["message"] == "Gorra bordada nueva\n\n#gorras #bordados"
    assert set(args["photo"]) == {"name", "mimetype", "s3key"}
    record = rt.state.get(REQ.idempotency_key)
    assert record is not None and record.state is PubState.PUBLICADO and record.permalink


def test_video_vertical_sale_como_reel(
    fb: ComposioPublisher, fake: FakeComposio, media: StubMedia
) -> None:
    media.kind, media.reel = "video", True
    fb.publish(REQ)
    assert fake.count("FACEBOOK_PUBLISH_PAGE_REEL") == 1
    assert fake.calls("FACEBOOK_PUBLISH_PAGE_REEL")[0]["video_state"] == "PUBLISHED"


def test_video_normal_usa_create_video_post(
    fb: ComposioPublisher, fake: FakeComposio, media: StubMedia
) -> None:
    media.kind = "video"
    fb.publish(REQ)
    assert fake.count("FACEBOOK_CREATE_VIDEO_POST") == 1


def test_publicar_dos_veces_no_duplica(fb: ComposioPublisher, fake: FakeComposio) -> None:
    first = fb.publish(REQ)
    second = fb.publish(REQ)
    assert first.external_id == second.external_id
    assert fake.count(PHOTO) == 1


def test_modo_real_apagado_no_llama_a_composio(
    fake: FakeComposio,
    clock: FixedClock,
    session_factory,
    sleeps,
    paused,
    media,  # type: ignore[no-untyped-def]
) -> None:
    rt = make_runtime(
        fake, clock, session_factory, sleeps=sleeps, paused=paused, media=media, real_mode=False
    )
    publisher = ComposioPublisher(rt, Platform.FACEBOOK)
    for call in (publisher.create_container, publisher.publish):
        with pytest.raises(RealPublishingDisabled):
            call(REQ)
    assert fake.requests == []


def test_http_200_con_fallo_es_permanente_y_no_deja_envio_en_duda(
    fb: ComposioPublisher, rt: ComposioRuntime, fake: FakeComposio
) -> None:
    fake.fault(PHOTO, "fail200", error="Invalid parameter")
    with pytest.raises(PermanentPublishError):
        fb.publish(REQ)
    record = rt.state.get(REQ.idempotency_key)
    assert record is not None and not record.unresolved and record.write_attempts == 0
    assert fb.get_status(REQ.idempotency_key).state is RemoteState.NO_PUBLICADO


@pytest.mark.parametrize("status", [401, 403, 422])
def test_cuenta_desconectada_pausa_la_red_y_avisa(
    fb: ComposioPublisher,
    rt: ComposioRuntime,
    fake: FakeComposio,
    paused: list,
    status: int,  # type: ignore[type-arg]
) -> None:
    fake.fault(PHOTO, "status_before", status=status)
    with pytest.raises(PermanentPublishError, match="Vuelva a conectar Facebook en Composio"):
        fb.publish(REQ)
    assert [p for p, _ in paused] == [Platform.FACEBOOK]
    assert "Vuelva a conectar Facebook en Composio" in paused[0][1]
    assert any("Vuelva a conectar Facebook en Composio" in n.title for n in notes(rt))
    before = len(fake.requests)
    with pytest.raises(PermanentPublishError):  # ya marcada: ni siquiera se llama
        fb.publish(request_for(key="otro-trabajo"))
    assert len(fake.requests) == before


def test_saldo_agotado_y_herramienta_obsoleta(
    fb: ComposioPublisher,
    rt: ComposioRuntime,
    fake: FakeComposio,
    paused: list,  # type: ignore[type-arg]
) -> None:
    fake.fault(PHOTO, "status_before", status=402)
    with pytest.raises(PermanentPublishError, match="saldo"):
        fb.publish(REQ)
    fake.fault(PHOTO, "status_before", status=410)
    with pytest.raises(PermanentPublishError, match="obsoleta"):
        fb.publish(request_for(key="otro"))
    assert len(paused) == 2
    assert {n.title for n in notes(rt)} >= {"Se agotó el saldo o el plan de Composio"}


def test_429_es_limite_con_retry_after_y_permite_reintentar(
    fb: ComposioPublisher, rt: ComposioRuntime, fake: FakeComposio
) -> None:
    fake.fault(PHOTO, "status_before", status=429, headers={"Retry-After": "45"})
    with pytest.raises(RateLimitedError) as info:
        fb.publish(REQ)
    assert info.value.retry_after_seconds == 45
    assert fb.publish(REQ).external_id  # el límite no gastó el reintento permitido
    assert fake.count(PHOTO) == 1


def test_sin_conexion_no_se_publico(fb: ComposioPublisher, fake: FakeComposio) -> None:
    fake.fault(PHOTO, "connect_error")
    with pytest.raises(TransientPublishError):
        fb.publish(REQ)
    assert fake.count(PHOTO) == 0


# ------------------------------------------------------------------------------ ambiguo
def test_ambiguo_con_efecto_se_resuelve_por_logs_sin_reenviar(
    fb: ComposioPublisher, rt: ComposioRuntime, fake: FakeComposio
) -> None:
    fake.fault(PHOTO, "timeout_after")  # se publicó, pero la respuesta se perdió
    with pytest.raises(AmbiguousPublishError):
        fb.publish(REQ)
    record = rt.state.get(REQ.idempotency_key)
    assert record is not None and record.state is PubState.INCIERTO and record.unresolved
    status = fb.get_status(REQ.idempotency_key)
    assert status.state is RemoteState.PUBLICADO and status.external_id in fake.posts
    # el motor vuelve a invocar publish: devuelve el resultado sin un segundo envío
    assert fb.publish(REQ).external_id == status.external_id
    assert fake.count(PHOTO) == 1


def test_ambiguo_con_logs_retrasados_se_resuelve_por_la_red(
    fb: ComposioPublisher, fake: FakeComposio
) -> None:
    fake.logs_visible = False  # los logs de Composio todavía no muestran nada
    fake.fault(PHOTO, "status_after", status=502)
    with pytest.raises(AmbiguousPublishError):
        fb.publish(REQ)
    status = fb.get_status(REQ.idempotency_key)  # busca en las últimas publicaciones de la página
    assert status.state is RemoteState.PUBLICADO
    assert fake.count(PHOTO) == 1


def test_ambiguo_sin_efecto_permite_un_solo_reintento(
    fb: ComposioPublisher, rt: ComposioRuntime, fake: FakeComposio, clock: FixedClock
) -> None:
    fake.logs_visible = False
    fake.fault(PHOTO, "timeout_before")  # NO se publicó
    with pytest.raises(AmbiguousPublishError):
        fb.publish(REQ)
    # Demasiado pronto: una búsqueda vacía no prueba nada.
    assert fb.get_status(REQ.idempotency_key).state is RemoteState.DESCONOCIDO
    with pytest.raises(AmbiguousPublishError):
        fb.publish(REQ)  # no se reenvía mientras haya duda
    assert fake.count(PHOTO) == 0
    clock.advance(timedelta(minutes=10))
    assert fb.get_status(REQ.idempotency_key).state is RemoteState.NO_PUBLICADO
    assert fb.publish(REQ).external_id  # único reintento, ya confirmado
    assert fake.count(PHOTO) == 1


def test_dos_ambiguos_seguidos_pide_revision_manual(
    fb: ComposioPublisher, rt: ComposioRuntime, fake: FakeComposio, clock: FixedClock
) -> None:
    fake.logs_visible = False
    for _ in range(2):
        fake.fault(PHOTO, "timeout_before")
        with pytest.raises(AmbiguousPublishError):
            fb.publish(REQ)
        clock.advance(timedelta(minutes=10))
        assert fb.get_status(REQ.idempotency_key).state is RemoteState.NO_PUBLICADO
    with pytest.raises(PermanentPublishError, match="revisión manual"):
        fb.publish(REQ)  # tercer envío: NO
    assert fake.count(PHOTO) == 0  # nunca llegó a ejecutarse (los dos fueron antes del efecto)
    assert len(fake.composio_requests()) > 0
    assert any("Revise Facebook" in n.title for n in notes(rt))


def test_un_log_fallido_prueba_que_no_se_publico(fb: ComposioPublisher, fake: FakeComposio) -> None:
    fake.fault(PHOTO, "status_after", status=500)
    fake.logs_visible = True
    with pytest.raises(AmbiguousPublishError):
        fb.publish(REQ)
    fake.logs[-1]["status"] = "failed"  # Composio registró el fallo de la red
    fake.posts.clear()  # y la publicación no existe
    assert fb.get_status(REQ.idempotency_key).state is RemoteState.NO_PUBLICADO


def test_duda_persistente_avisa_al_dueno_una_sola_vez(
    fb: ComposioPublisher, rt: ComposioRuntime, fake: FakeComposio
) -> None:
    fake.logs_visible = False
    fake.fault(PHOTO, "timeout_before")
    with pytest.raises(AmbiguousPublishError):
        fb.publish(REQ)
    for _ in range(5):
        assert fb.get_status(REQ.idempotency_key).state is RemoteState.DESCONOCIDO
    assert len([n for n in notes(rt) if "Revise Facebook" in n.title]) == 1


def test_exito_pero_sin_verificar_queda_en_verificando_y_no_reenvia(
    fb: ComposioPublisher, rt: ComposioRuntime, fake: FakeComposio
) -> None:
    fake.verify_visible = False  # la red aún no muestra el enlace permanente
    with pytest.raises(AmbiguousPublishError):
        fb.publish(REQ)
    record = rt.state.get(REQ.idempotency_key)
    assert record is not None and record.state is PubState.VERIFICANDO and record.external_id
    assert fb.get_status(REQ.idempotency_key).state is RemoteState.DESCONOCIDO
    fake.verify_visible = True
    status = fb.get_status(REQ.idempotency_key)
    assert status.state is RemoteState.PUBLICADO and status.external_id == record.external_id
    assert fake.count(PHOTO) == 1


def test_sin_registro_local_get_status_dice_no_publicado(
    fb: ComposioPublisher, fake: FakeComposio
) -> None:
    assert fb.get_status("nunca-enviado").state is RemoteState.NO_PUBLICADO
    assert fake.requests == []


def test_get_status_nunca_lanza(fb: ComposioPublisher, fake: FakeComposio) -> None:
    fake.fault(PHOTO, "timeout_after")
    with pytest.raises(AmbiguousPublishError):
        fb.publish(REQ)
    fake.fault("FACEBOOK_GET_POST", "status_before", status=503, times=20)
    fake.logs_visible = False
    assert fb.get_status(REQ.idempotency_key).state is RemoteState.DESCONOCIDO


# ------------------------------------------------------------------------------ secretos
def test_la_clave_y_los_argumentos_no_se_filtran(
    fb: ComposioPublisher,
    rt: ComposioRuntime,
    fake: FakeComposio,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    fake.fault(PHOTO, "timeout_after")
    with pytest.raises(AmbiguousPublishError) as info:
        fb.publish(REQ)
    fb.get_status(REQ.idempotency_key)
    fake.fault(PHOTO, "status_before", status=401)
    with pytest.raises(PermanentPublishError) as info2:
        fb.publish(request_for(key="otra"))
    assert API_KEY not in caplog.text
    assert API_KEY not in str(info.value) + str(info2.value)
    with rt.session_factory() as session:
        blobs = [json.dumps(e.payload) for e in session.scalars(select(AuditEvent))]
        blobs += [json.dumps(s.value) for s in session.scalars(select(Setting))]
        blobs += [n.title + n.message for n in session.scalars(select(Notification))]
        audit = [e for e in session.scalars(select(AuditEvent)) if e.action == "composio.execute"]
    assert audit, "cada acción enviada a Composio queda auditada"
    assert all(API_KEY not in blob for blob in blobs)
    assert all("Gorra bordada" not in blob for blob in blobs if "composio.pub" in blob)
    # la huella local no guarda la clave de idempotencia ni el texto completo
    assert all(REQ.idempotency_key not in blob for blob in blobs)
    for payload in (e.payload or {} for e in audit):
        assert set(payload) <= {"herramienta", "plataforma", "huella", "ok", "error", "log_id"}
