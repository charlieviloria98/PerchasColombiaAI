"""El simulador nunca llama a Composio; el modo real sigue apagado por defecto (T-43)."""

from __future__ import annotations

import pytest

from app.automation.publishers import PublisherRegistry
from app.integrations.base import PublisherPort, PublisherUnavailableError
from app.integrations.composio.publisher import ComposioPublisher, build_composio_publishers
from app.integrations.composio.runtime import ComposioRuntime
from app.integrations.simulator.publisher import SimulatorPublisher
from app.models.enums import Platform
from tests.composio.conftest import request_for
from tests.composio.fake_composio import FakeComposio


def test_con_modo_real_apagado_se_usa_el_simulador_y_composio_no_recibe_nada(
    rt: ComposioRuntime, fake: FakeComposio
) -> None:
    registry = PublisherRegistry(
        SimulatorPublisher(), lambda _p: False, build_composio_publishers(rt)
    )
    for platform in (Platform.FACEBOOK, Platform.INSTAGRAM):
        publisher = registry.resolve(platform)
        assert publisher.is_simulator
        request = request_for(platform, key=f"sim-{platform.value}")
        publisher.create_container(request)
        result = publisher.publish(request)
        assert result.simulated
    assert fake.requests == []


def test_con_modo_real_se_resuelve_composio_solo_para_fb_e_ig(rt: ComposioRuntime) -> None:
    registry = PublisherRegistry(
        SimulatorPublisher(), lambda _p: True, build_composio_publishers(rt)
    )
    assert isinstance(registry.resolve(Platform.FACEBOOK), ComposioPublisher)
    assert isinstance(registry.resolve(Platform.INSTAGRAM), ComposioPublisher)
    for platform in (Platform.TIKTOK, Platform.WHATSAPP):  # asistidos: nunca publican por API
        with pytest.raises(PublisherUnavailableError):
            registry.resolve(platform)


def test_el_publicador_de_composio_cumple_el_puerto(rt: ComposioRuntime) -> None:
    publisher = ComposioPublisher(rt, Platform.FACEBOOK)
    assert isinstance(publisher, PublisherPort)
    assert publisher.is_simulator is False
