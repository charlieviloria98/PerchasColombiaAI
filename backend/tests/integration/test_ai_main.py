"""Integración Fase 5: create_app registra el motor de IA."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.ai.factory import SwitchingTextProvider
from app.ai.models import AuthorizedFacts
from app.ai.revalidator import CopyRevalidator
from app.ai.service import CopyService
from app.automation.revalidation import PromotionCampaignRevalidator
from app.core.secrets import InMemorySecretStore
from app.models.enums import Platform
from tests.ai.helpers import context


def test_get_y_put_settings_ai_con_sesion_y_csrf(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    assert client.get("/api/settings/ai").json()["modelo"] == "claude-opus-5-5"
    response = client.put(
        "/api/settings/ai",
        json={"modelo": "claude-sonnet-5-5", "limite_mensual_cop": 20_000},
        headers=csrf_headers,
    )
    # 200 (y no 404) prueba que el router de IA va ANTES del generico /api/settings/{clave}
    assert response.status_code == 200, response.text
    assert client.get("/api/settings/ai").json() == {
        "proveedor": "claude",
        "modelo": "claude-sonnet-5-5",
        "limite_mensual_cop": 20_000,
    }


def test_settings_ai_exige_sesion(anon_client: TestClient) -> None:
    assert anon_client.get("/api/settings/ai").status_code == 401


def test_el_motor_tiene_el_copy_revalidator(client: TestClient) -> None:
    kinds = [type(r) for r in client.app.state.automation.revalidators]  # type: ignore[attr-defined]
    assert kinds == [PromotionCampaignRevalidator, CopyRevalidator]


def test_proveedor_simulado_sin_clave_y_copy_service(client: TestClient) -> None:
    state = client.app.state  # type: ignore[attr-defined]
    assert isinstance(state.text_provider, SwitchingTextProvider)
    assert state.text_provider.is_simulated is True  # sin modo real ni clave: nunca Claude
    with state.session_factory() as session:
        service = state.copy_service_factory(session)
        assert isinstance(service, CopyService)
        ctx = context(platforms=(Platform.INSTAGRAM,), facts=AuthorizedFacts())
        outcome = service.generate(ctx)
        assert outcome.ok and outcome.cost_micro_usd == 0


def test_el_proveedor_elige_claude_solo_con_modo_real_y_clave() -> None:
    store = InMemorySecretStore()
    mode = {"real": False}
    provider = SwitchingTextProvider(store, lambda: None, lambda: mode["real"])  # type: ignore[arg-type]
    assert provider.is_simulated is True
    mode["real"] = True
    assert provider.is_simulated is True  # modo real, pero sin clave
    store.set("anthropic_api_key", "FAKE-" + "otra-clave-123")
    assert provider.is_simulated is False
    mode["real"] = False
    assert provider.is_simulated is True
