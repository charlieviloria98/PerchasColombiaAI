"""``ComposioMetricsSource.fetch``: tipos claros, dos formas de respuesta y errores acotados."""

from __future__ import annotations

import asyncio

import pytest

from app.integrations.composio.metrics import (
    ComposioMetricsSource,
    MetricsUnavailableError,
    PostMetrics,
    PostRef,
)
from app.integrations.composio.runtime import ComposioRuntime
from app.models.enums import Platform
from tests.composio.fake_composio import FakeComposio


@pytest.mark.parametrize("shape", ["values", "total_value"])
def test_metricas_de_instagram(rt: ComposioRuntime, fake: FakeComposio, shape: str) -> None:
    fake.metrics_shape = shape
    metrics = ComposioMetricsSource(rt).fetch(PostRef(Platform.INSTAGRAM, "17900001"))
    assert isinstance(metrics, PostMetrics)
    assert (metrics.views, metrics.reach, metrics.saves, metrics.likes) == (500, 300, 12, 40)
    assert (metrics.comments, metrics.shares, metrics.total_interactions) == (5, 7, 64)
    assert metrics.extra == {} and metrics.fetched_at == rt.clock.now()
    args = fake.calls("INSTAGRAM_GET_IG_MEDIA_INSIGHTS")[0]
    assert args["period"] == "lifetime" and args["ig_media_id"] == "17900001"


def test_metricas_de_facebook_solo_las_vigentes(rt: ComposioRuntime, fake: FakeComposio) -> None:
    metrics = asyncio.run(
        ComposioMetricsSource(rt).fetch_async(PostRef(Platform.FACEBOOK, "100_200"))
    )
    assert (metrics.views, metrics.reach) == (120, 80)
    assert metrics.likes is None and metrics.total_interactions is None
    assert fake.calls("FACEBOOK_GET_POST_INSIGHTS")[0]["metric"] == (
        "post_media_view,post_total_media_view_unique"
    )


def test_errores_se_acotan(rt: ComposioRuntime, fake: FakeComposio) -> None:
    source = ComposioMetricsSource(rt)
    with pytest.raises(MetricsUnavailableError):
        source.fetch(PostRef(Platform.TIKTOK, "1"))
    fake.fault("INSTAGRAM_GET_IG_MEDIA_INSIGHTS", "status_before", status=401)
    with pytest.raises(MetricsUnavailableError):
        source.fetch(PostRef(Platform.INSTAGRAM, "1"))
    rt.settings.clear_accounts()
    with pytest.raises(MetricsUnavailableError):
        source.fetch(PostRef(Platform.FACEBOOK, "1"))
