"""``ComposioPublisher`` de Instagram: dos pasos, ``creation_id``, caducidad, cuota y ambiguo."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.core.clock import FixedClock
from app.integrations.base import (
    AmbiguousPublishError,
    PermanentPublishError,
    PublisherUnavailableError,
    RateLimitedError,
    RemoteState,
)
from app.integrations.composio.publisher import ComposioPublisher, build_composio_publishers
from app.integrations.composio.runtime import ComposioRuntime
from app.integrations.composio.state import PubState
from app.models.enums import Platform
from tests.composio.conftest import StubMedia, request_for
from tests.composio.fake_composio import FakeComposio

CREATE = "INSTAGRAM_POST_IG_USER_MEDIA"
PUBLISH = "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH"
LIMIT = "INSTAGRAM_GET_IG_USER_CONTENT_PUBLISHING_LIMIT"
GET = "INSTAGRAM_GET_IG_MEDIA"
REQ = request_for(Platform.INSTAGRAM, key="job-ig-0001")


def test_foto_en_dos_pasos_con_image_file_y_verificacion(
    ig: ComposioPublisher, rt: ComposioRuntime, fake: FakeComposio
) -> None:
    container = ig.create_container(REQ)
    assert container.container_id.startswith("CNT")
    # El creation_id queda guardado ANTES de publicar.
    record = rt.state.get(REQ.idempotency_key)
    assert record is not None and record.creation_id == container.container_id
    assert record.state is PubState.CONTENEDOR_CREADO
    result = ig.publish(
        request_for(
            Platform.INSTAGRAM, key=REQ.idempotency_key, container_id=container.container_id
        )
    )
    assert result.external_id in fake.posts and not result.simulated
    assert [s for s, _ in fake.executions] == [LIMIT, CREATE, PUBLISH, GET]  # cuota primero
    create_args = fake.calls(CREATE)[0]
    assert set(create_args["image_file"]) == {"name", "mimetype", "s3key"}  # ADR-023
    assert "image_url" not in create_args and "video_url" not in create_args
    assert fake.calls(PUBLISH)[0]["creation_id"] == container.container_id
    final = rt.state.get(REQ.idempotency_key)
    assert final is not None and final.state is PubState.PUBLICADO and final.permalink


def test_reel_con_video(ig: ComposioPublisher, fake: FakeComposio, media: StubMedia) -> None:
    media.kind, media.reel = "video", True
    ig.create_container(REQ)
    ig.publish(REQ)
    args = fake.calls(CREATE)[0]
    assert args["media_type"] == "REELS" and set(args["video_file"]) == {
        "name",
        "mimetype",
        "s3key",
    }
    assert fake.calls(PUBLISH)[0]["max_wait_seconds"] == 300


def test_cuota_agotada_no_crea_nada(ig: ComposioPublisher, fake: FakeComposio) -> None:
    fake.quota_usage = 25
    with pytest.raises(RateLimitedError) as info:
        ig.create_container(REQ)
    assert info.value.retry_after_seconds >= 3600
    assert fake.count(CREATE) == 0


def test_cuota_ilegible_no_bloquea(ig: ComposioPublisher, fake: FakeComposio) -> None:
    fake.fault(LIMIT, "fail200", error="Invalid parameter")
    assert ig.create_container(REQ).container_id


def test_creation_id_vigente_se_reutiliza_y_nunca_se_repite_create(
    ig: ComposioPublisher, fake: FakeComposio
) -> None:
    first = ig.create_container(REQ)
    again = ig.create_container(REQ)
    assert again.container_id == first.container_id and again.extra == {"reutilizado": "si"}
    ig.publish(REQ)
    assert fake.count(CREATE) == 1 and fake.count(PUBLISH) == 1


def test_el_creation_id_sobrevive_a_un_reinicio(
    rt: ComposioRuntime, ig: ComposioPublisher, fake: FakeComposio
) -> None:
    created = ig.create_container(REQ)
    nuevo = ComposioPublisher(rt, Platform.INSTAGRAM)  # "proceso nuevo": mismo estado en la BD
    nuevo.publish(REQ)
    assert fake.count(CREATE) == 1
    assert fake.calls(PUBLISH)[0]["creation_id"] == created.container_id


def test_contenedor_caducado_se_crea_uno_nuevo(
    ig: ComposioPublisher, fake: FakeComposio, clock: FixedClock
) -> None:
    old = ig.create_container(REQ)
    clock.advance(timedelta(hours=24))
    new = ig.create_container(REQ)  # ya no es vigente
    assert new.container_id != old.container_id
    assert fake.count(CREATE) == 2
    ig.publish(REQ)
    assert fake.calls(PUBLISH)[0]["creation_id"] == new.container_id


def test_publish_con_contenedor_caducado_crea_uno_nuevo_antes_de_publicar(
    ig: ComposioPublisher, fake: FakeComposio, clock: FixedClock
) -> None:
    old = ig.create_container(REQ)
    clock.advance(timedelta(hours=25))
    ig.publish(
        request_for(Platform.INSTAGRAM, key=REQ.idempotency_key, container_id=old.container_id)
    )
    assert fake.count(CREATE) == 2
    assert fake.calls(PUBLISH)[0]["creation_id"] != old.container_id


def test_ambiguo_en_publish_con_efecto_no_repite_create_ni_publish(
    ig: ComposioPublisher, rt: ComposioRuntime, fake: FakeComposio
) -> None:
    ig.create_container(REQ)
    fake.fault(PUBLISH, "timeout_after")  # se publicó; la respuesta se perdió
    with pytest.raises(AmbiguousPublishError):
        ig.publish(REQ)
    status = ig.get_status(REQ.idempotency_key)
    assert status.state is RemoteState.PUBLICADO and status.external_id in fake.posts
    assert ig.publish(REQ).external_id == status.external_id
    assert fake.count(CREATE) == 1 and fake.count(PUBLISH) == 1


def test_ambiguo_sin_efecto_confirmado_reintenta_con_el_mismo_contenedor(
    ig: ComposioPublisher, fake: FakeComposio, clock: FixedClock
) -> None:
    created = ig.create_container(REQ)
    fake.logs_visible = False
    fake.fault(PUBLISH, "timeout_before")
    with pytest.raises(AmbiguousPublishError):
        ig.publish(REQ)
    clock.advance(timedelta(minutes=10))
    assert ig.get_status(REQ.idempotency_key).state is RemoteState.NO_PUBLICADO
    ig.publish(REQ)
    assert fake.count(CREATE) == 1
    assert fake.calls(PUBLISH)[0]["creation_id"] == created.container_id


def test_ambiguo_confirmado_con_contenedor_caducado_crea_uno_nuevo(
    ig: ComposioPublisher, fake: FakeComposio, clock: FixedClock
) -> None:
    ig.create_container(REQ)
    fake.logs_visible = False
    fake.fault(PUBLISH, "timeout_before")
    with pytest.raises(AmbiguousPublishError):
        ig.publish(REQ)
    clock.advance(timedelta(hours=25))
    assert ig.get_status(REQ.idempotency_key).state is RemoteState.NO_PUBLICADO
    ig.publish(REQ)
    assert fake.count(CREATE) == 2 and fake.count(PUBLISH) == 1


def test_sin_listado_de_instagram_no_se_declara_no_publicado_sin_logs(
    ig: ComposioPublisher, fake: FakeComposio, clock: FixedClock
) -> None:
    ig.create_container(REQ)
    fake.logs_visible = False
    fake.ig_list_supported = False  # herramienta de listado NO CONFIRMADA
    fake.fault(PUBLISH, "timeout_after")
    with pytest.raises(AmbiguousPublishError):
        ig.publish(REQ)
    clock.advance(timedelta(minutes=30))
    assert ig.get_status(REQ.idempotency_key).state is RemoteState.DESCONOCIDO
    with pytest.raises(AmbiguousPublishError):
        ig.publish(REQ)
    assert fake.count(PUBLISH) == 1


def test_cuenta_rechazada_en_instagram_pausa_solo_instagram(
    ig: ComposioPublisher,
    fake: FakeComposio,
    paused: list,  # type: ignore[type-arg]
) -> None:
    fake.fault(LIMIT, "status_before", status=403, times=3)
    with pytest.raises(PermanentPublishError, match="Vuelva a conectar Instagram en Composio"):
        ig.create_container(REQ)
    assert [p for p, _ in paused] == [Platform.INSTAGRAM]


def test_publicador_de_la_red_equivocada_y_sin_cuenta(
    rt: ComposioRuntime, ig: ComposioPublisher
) -> None:
    with pytest.raises(PermanentPublishError):
        ig.publish(request_for(Platform.FACEBOOK))
    rt.settings.clear_accounts()
    with pytest.raises(PublisherUnavailableError):
        ig.publish(REQ)


def test_sin_origen_de_archivos_no_publica(
    rt: ComposioRuntime, ig: ComposioPublisher, fake: FakeComposio
) -> None:
    rt.media = None
    with pytest.raises(PublisherUnavailableError):
        ig.create_container(REQ)
    assert fake.requests == []


def test_fabrica_de_publicadores(rt: ComposioRuntime) -> None:
    built = build_composio_publishers(rt)
    assert set(built) == {Platform.FACEBOOK, Platform.INSTAGRAM}
    assert all(not p.is_simulator for p in built.values())
    with pytest.raises(ValueError):
        ComposioPublisher(rt, Platform.TIKTOK)
