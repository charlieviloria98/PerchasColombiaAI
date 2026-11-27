"""Arranque completo (``create_app`` + lifespan) sin red: módulos conectados y apagado limpio."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.clock import FixedClock
from app.core.config import Settings
from app.core.secrets import InMemorySecretStore
from app.main import create_app
from app.models.campaigns import Campaign, PriorityRule
from app.models.content import ContentCategory
from app.models.enums import CampaignStatus, Platform
from app.wiring.install import WiringOptions

BASE = "http://127.0.0.1:8765"


def _boot(
    settings: Settings, clock: FixedClock, options: WiringOptions, *, jobs: bool
) -> tuple[FastAPI, list[str]]:
    tokens: list[str] = []
    options.start_jobs = jobs
    app = create_app(
        settings,
        clock=clock,
        bootstrap_sink=tokens.append,
        secret_store=InMemorySecretStore(),
        start_automation=True,
        integrations=options,
    )
    return app, tokens


def _login(client: TestClient, tokens: list[str]) -> dict[str, str]:
    assert (
        client.get("/bootstrap", params={"t": tokens[0]}, follow_redirects=False).status_code == 303
    )
    token = client.get("/api/csrf").json()["csrf_token"]
    return {"Origin": BASE, "X-CSRF-Token": token, "Content-Type": "application/json"}


def test_arranque_completo_conecta_los_modulos_y_apaga_limpio(
    settings: Settings, clock: FixedClock, options: WiringOptions
) -> None:
    app, tokens = _boot(settings, clock, options, jobs=True)
    with TestClient(app, base_url=BASE) as client:
        csrf = _login(client, tokens)
        wiring = app.state.wiring
        # Schedulers: motor, sondeo de Google + mantenimiento, analítica.
        assert app.state.automation.scheduler_running
        assert wiring.scheduler is not None and wiring.scheduler.running
        job_ids = {j.id for j in wiring.scheduler.get_jobs()}
        assert {"google-poll", "integracion-mantenimiento"} <= job_ids
        assert app.state.analytics.scheduler is not None and app.state.analytics.scheduler.running
        # Puertos reales (P-16, P-21, P-30, P-32).
        assert app.state.planning.facts_provider.__name__ == "provider"
        assert app.state.approvals.confirmation is app.state.confirmation
        assert app.state.approvals.media is app.state.media_store
        assert app.state.composio_runtime.media is app.state.media_store
        real = app.state.automation.publishers._real
        assert set(real) == {
            Platform.FACEBOOK,
            Platform.INSTAGRAM,
            Platform.WHATSAPP,
            Platform.TIKTOK,
        }
        # Routers de todos los módulos responden (sin 404 de ruta ni 503 de «no instalado»).
        for path in (
            "/api/oauth/google/status",
            "/api/drive/status",
            "/api/master-document",
            "/api/composio/status",
            "/api/campaigns",
            "/api/priorities",
            "/api/priorities/rules",
            "/api/settings/budget",
            "/api/calendar",
            "/api/approvals",
            "/api/approvals/config",
            "/api/backups",
            "/api/notifications/unread",
            "/api/reports",
            "/api/competitors",
        ):
            r = client.get(path)
            assert r.status_code not in (404, 503), (path, r.status_code, r.text)
        # P-26: ultimo_respaldo en GET /api/settings (forma plana del contrato).
        body = client.get("/api/settings").json()
        assert body["ultimo_respaldo"] is None and body["modo_real"] is False
        assert body["version"] and body["zona_horaria"] == "America/Bogota"
        # La aprobación ya puede desactivarse SOLO con código: sin él, 428 (P-31).
        r = client.post("/api/approvals/desactivar", json={}, headers=csrf)
        assert r.status_code == 428
    # Apagado limpio de TODOS los schedulers.
    assert not app.state.automation.scheduler_running
    assert wiring.scheduler is None
    assert app.state.analytics.scheduler is None


def test_P17_el_arranque_crea_las_reglas_y_el_mantenimiento_finaliza_campanas(
    settings: Settings, clock: FixedClock, options: WiringOptions
) -> None:
    app, tokens = _boot(settings, clock, options, jobs=False)
    with TestClient(app, base_url=BASE) as client:
        _login(client, tokens)
        factory = app.state.session_factory
        with factory() as s:
            protected = list(
                s.scalars(select(PriorityRule).where(PriorityRule.protected.is_(True)))
            )
            assert protected, "ensure_rules() no se ejecutó al arrancar"
            s.add(ContentCategory(name="Bordados", slug="bordados", priority=40, active=True))
            s.add(
                Campaign(
                    name="Vieja",
                    status=CampaignStatus.ACTIVA,
                    starts_on=date(2026, 1, 1),
                    ends_on=date(2026, 12, 31),
                )
            )
            s.commit()
        app.state.wiring.run_maintenance()  # lo que hace el scheduler cada 30 min
        with factory() as s:
            rule = s.scalars(select(PriorityRule).where(PriorityRule.name == "peso:bordados")).one()
            assert rule.ai_adjustable and rule.min_weight <= 40 <= rule.max_weight
            campaign = s.scalars(select(Campaign)).one()
            assert campaign.status is CampaignStatus.FINALIZADA  # finalize_expired()


def test_P17_reglas_del_administrador_get_y_put(
    settings: Settings, clock: FixedClock, options: WiringOptions
) -> None:
    app, tokens = _boot(settings, clock, options, jobs=False)
    with TestClient(app, base_url=BASE) as client:
        csrf = _login(client, tokens)
        with app.state.session_factory() as s:
            s.add(ContentCategory(name="Estampados", slug="estampados", priority=30, active=True))
            s.commit()
        assert client.get("/api/priorities/rules").json() == {"items": [], "total": 0}
        body = {
            "nombre": "no-estampados-lunes",
            "accion": "excluir",
            "categoria": "estampados",
            "dias_semana": [0],
        }
        put = client.put("/api/priorities/rules", json=body, headers=csrf)
        assert put.status_code == 200, put.text
        listed = client.get("/api/priorities/rules").json()
        assert listed["total"] == 1 and listed["items"][0]["nombre"] == "no-estampados-lunes"
        assert listed["items"][0]["dias_semana"] == [0]
        # Validaciones: acción inválida y categoría inexistente.
        bad = client.put("/api/priorities/rules", json={**body, "accion": "borrar"}, headers=csrf)
        assert bad.status_code == 422
        missing = client.put(
            "/api/priorities/rules", json={**body, "categoria": "nada"}, headers=csrf
        )
        assert missing.status_code == 404
        # Sin sesión no hay acceso.
        assert TestClient(app, base_url=BASE).get("/api/priorities/rules").status_code == 401


def test_sin_integraciones_la_app_queda_como_antes(settings: Settings, clock: FixedClock) -> None:
    app = create_app(settings, clock=clock, bootstrap_sink=lambda _t: None)
    assert getattr(app.state, "wiring", None) is None
    with pytest.raises(ValueError):
        create_app(settings, clock=clock, integrations=WiringOptions())  # sin secret_store


def test_P17_una_regla_creada_por_la_api_afecta_la_eleccion(
    settings: Settings, clock: FixedClock, options: WiringOptions
) -> None:
    """La franja usa las etiquetas del planificador (manana/tarde) y la exclusión actúa."""
    from datetime import UTC, datetime

    from app.models.audit import AuditEvent
    from app.models.content import MediaFile
    from app.models.enums import MediaType

    app, tokens = _boot(settings, clock, options, jobs=False)
    with TestClient(app, base_url=BASE) as client:
        csrf = _login(client, tokens)
        with app.state.session_factory() as s:
            cat = ContentCategory(name="Bordados", slug="bordados", priority=50, active=True)
            s.add(cat)
            s.flush()
            s.add(
                MediaFile(
                    drive_file_id="B1", name="B1", media_type=MediaType.IMAGEN, category_id=cat.id
                )
            )
            s.commit()
        rule = {
            "nombre": "sin-bordados",
            "accion": "excluir",
            "categoria": "bordados",
            "franja": "tarde",
        }
        bad = client.put("/api/priorities/rules", json={**rule, "franja": "08:30"}, headers=csrf)
        assert bad.status_code == 422  # ya no se aceptan horas
        assert client.put("/api/priorities/rules", json=rule, headers=csrf).status_code == 200
        planner = app.state.automation.planner
        morning = datetime(2027, 2, 15, 13, 30, tzinfo=UTC)  # 08:30 Bogotá -> «manana»
        evening = datetime(2027, 2, 15, 22, 30, tzinfo=UTC)  # 17:30 Bogotá -> «tarde»

        def actions() -> list[str]:
            with app.state.session_factory() as s:
                return [
                    e.action
                    for e in s.scalars(select(AuditEvent))
                    if e.action.startswith("planner")
                ]

        planner.plan_for_slot(morning)
        # Por la mañana el archivo SÍ es elegible: llega a descargarse (Drive no conectado).
        assert actions().count("planner.file_discarded") == 1
        planner.plan_for_slot(evening)
        # Por la tarde la regla lo excluye en R0: ni siquiera se intenta.
        assert actions().count("planner.file_discarded") == 1
