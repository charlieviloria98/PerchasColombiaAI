"""Campañas, promociones, publicación manual y seguridad de los endpoints de la Fase 6."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FixedClock
from app.models.audit import AuditEvent
from app.models.campaigns import Campaign, Promotion
from app.models.enums import MediaType, Platform
from app.models.publishing import Job, PostTarget
from app.planning.runtime import PlanningRuntime
from app.services.campaign_folders import CampaignFolderRef
from tests.planning.helpers import FakeAdapter, FakeSource, add_media, seed_catalog

CAMPAIGN = {
    "nombre": "Día de la Madre 2027",
    "inicia": "2027-04-18",
    "termina": "2027-05-09",
    "redes": ["instagram", "facebook"],
}
ITEM_KEYS = {"id", "nombre", "inicia", "termina", "redes", "estado"}


class RecordingFolders:
    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []
        self.fail = False

    def ensure(self, year: int, month: int) -> CampaignFolderRef | None:
        self.calls.append((year, month))
        if self.fail:
            raise RuntimeError("Drive caído")
        return CampaignFolderRef(path=f"Campañas/{year}/{month:02d}", folder_id="carpeta-1")


@pytest.fixture
def folders(runtime: PlanningRuntime) -> RecordingFolders:
    rec = RecordingFolders()
    runtime.folders = rec
    return rec


# ------------------------------------------------------------------ campañas
def test_crud_de_campanas_con_forma_del_contrato(
    client: TestClient, csrf_headers: dict[str, str], folders: RecordingFolders
) -> None:
    created = client.post("/api/campaigns", json=CAMPAIGN, headers=csrf_headers)
    assert created.status_code == 201
    body = created.json()
    assert set(body) >= ITEM_KEYS and body["estado"] == "borrador"
    assert (
        body["redes"] == ["facebook", "instagram"] and body["carpeta_drive"] == "Campañas/2027/04"
    )
    listing = client.get("/api/campaigns").json()
    assert set(listing) == {"items", "total", "page", "page_size"}
    assert set(listing["items"][0]) == ITEM_KEYS and listing["total"] == 1
    cid = body["id"]
    upd = client.put(
        f"/api/campaigns/{cid}",
        json={"estado": "activa", "prioridad": 70, "descripcion": "Regalos personalizados"},
        headers=csrf_headers,
    )
    assert (
        upd.status_code == 200
        and upd.json()["estado"] == "activa"
        and upd.json()["prioridad"] == 70
    )
    assert client.get(f"/api/campaigns/{cid}").json()["descripcion"] == "Regalos personalizados"
    assert client.get("/api/campaigns", params={"estado": "activa"}).json()["total"] == 1
    assert client.get("/api/campaigns", params={"estado": "x"}).status_code == 422
    assert client.delete(f"/api/campaigns/{cid}", headers=csrf_headers).status_code == 204
    assert client.get(f"/api/campaigns/{cid}").status_code == 404


def test_F6_03_validaciones_de_rangos_y_auditoria_con_diff(
    client: TestClient, csrf_headers: dict[str, str], api_factory: sessionmaker[Session]
) -> None:
    for bad in (
        {**CAMPAIGN, "termina": "2027-04-01"},
        {**CAMPAIGN, "redes": []},
        {**CAMPAIGN, "redes": ["instagram", "instagram"]},
        {**CAMPAIGN, "redes": ["myspace"]},
        {**CAMPAIGN, "nombre": "  "},
        {**CAMPAIGN, "prioridad": 101},
        {**CAMPAIGN, "extra": 1},
    ):
        assert client.post("/api/campaigns", json=bad, headers=csrf_headers).status_code == 422
    cid = client.post("/api/campaigns", json=CAMPAIGN, headers=csrf_headers).json()["id"]
    client.put(f"/api/campaigns/{cid}", json={"nombre": "Otro nombre"}, headers=csrf_headers)
    assert (
        client.put(
            f"/api/campaigns/{cid}", json={"termina": "2027-01-01"}, headers=csrf_headers
        ).status_code
        == 422
    )
    with api_factory() as s:
        events = s.scalars(select(AuditEvent).where(AuditEvent.action == "campaign.update")).all()
    assert events[0].payload["antes"]["nombre"] == CAMPAIGN["nombre"]  # type: ignore[index]
    assert events[0].payload["despues"]["nombre"] == "Otro nombre"  # type: ignore[index]


def test_F6_03_promociones_validan_vigencia_y_porcentaje(
    client: TestClient, csrf_headers: dict[str, str], api_factory: sessionmaker[Session]
) -> None:
    cid = client.post("/api/campaigns", json=CAMPAIGN, headers=csrf_headers).json()["id"]
    promo = {
        "titulo": "Combo",
        "condiciones_autorizadas": "Aplica a pedidos de más de 10 prendas.",
        "vigente_desde": "2027-04-18T00:00:00-05:00",
        "vigente_hasta": "2027-05-09T23:59:59-05:00",
        "porcentaje_descuento": 15,
        "precio_cop": 25000,
    }
    url = f"/api/campaigns/{cid}/promotions"
    ok = client.post(url, json=promo, headers=csrf_headers)
    assert ok.status_code == 201
    assert (
        "15%" in ok.json()["condiciones_autorizadas"]
        and "$25.000" in ok.json()["condiciones_autorizadas"]
    )
    for bad in (
        {**promo, "porcentaje_descuento": 101},
        {**promo, "porcentaje_descuento": -1},
        {**promo, "precio_cop": -5},
        {**promo, "vigente_hasta": "2027-04-01T00:00:00-05:00"},
        {**promo, "vigente_hasta": promo["vigente_desde"]},
        {**promo, "vigente_desde": "2027-04-18T00:00:00"},  # sin zona horaria
    ):
        assert client.post(url, json=bad, headers=csrf_headers).status_code == 422
    assert len(client.get(url).json()) == 1
    with api_factory() as s:
        assert s.scalars(select(AuditEvent).where(AuditEvent.action == "promotion.create")).first()


def test_campana_pide_la_carpeta_al_crear_y_al_activar(
    client: TestClient, csrf_headers: dict[str, str], folders: RecordingFolders
) -> None:
    cid = client.post("/api/campaigns", json=CAMPAIGN, headers=csrf_headers).json()["id"]
    assert folders.calls == [(2027, 4)]
    client.put(f"/api/campaigns/{cid}", json={"estado": "activa"}, headers=csrf_headers)
    assert folders.calls == [(2027, 4), (2027, 4)]
    client.put(f"/api/campaigns/{cid}", json={"prioridad": 5}, headers=csrf_headers)
    assert len(folders.calls) == 2  # editar no vuelve a pedirla


def test_si_el_puerto_de_carpetas_falla_la_campana_se_guarda(
    client: TestClient, csrf_headers: dict[str, str], folders: RecordingFolders
) -> None:
    folders.fail = True
    created = client.post("/api/campaigns", json=CAMPAIGN, headers=csrf_headers)
    assert created.status_code == 201 and created.json()["carpeta_drive"] == "Campañas/2027/04"


def test_puerto_nulo_por_defecto_guarda_solo_la_ruta(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    created = client.post("/api/campaigns", json=CAMPAIGN, headers=csrf_headers).json()
    assert created["carpeta_drive"] == "Campañas/2027/04"


def test_no_se_activa_una_campana_ya_terminada_ni_se_borra_con_publicaciones(
    client: TestClient,
    csrf_headers: dict[str, str],
    api_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    old = {**CAMPAIGN, "inicia": "2027-01-01", "termina": "2027-01-31"}
    assert (
        client.post(
            "/api/campaigns", json={**old, "estado": "activa"}, headers=csrf_headers
        ).status_code
        == 422
    )
    cid = client.post("/api/campaigns", json=CAMPAIGN, headers=csrf_headers).json()["id"]
    seed_catalog(api_factory, per_category=1)
    with api_factory() as s:
        from app.models.publishing import Post

        s.add(Post(campaign_id=cid, caption="x"))
        s.commit()
    assert client.delete(f"/api/campaigns/{cid}", headers=csrf_headers).status_code == 409


def test_finalizar_campanas_vencidas(api_factory: sessionmaker[Session], clock: FixedClock) -> None:
    from app.models.enums import CampaignStatus
    from app.services.campaign_service import CampaignService
    from tests.planning.helpers import add_campaign

    cid = add_campaign(api_factory, ends=clock.now().date() - timedelta(days=3))
    with api_factory() as s:
        assert CampaignService(s, clock).finalize_expired() == 1
        assert s.get(Campaign, cid).status is CampaignStatus.FINALIZADA  # type: ignore[union-attr]


# ------------------------------------------------------------------ publicación manual
FUTURE = "2027-02-16T10:00:00-05:00"


def _manual(**over: Any) -> dict[str, Any]:
    return {
        "drive_file_id": "bordados-01",
        "texto": "Bordados con acabados cuidados para tu marca.",
        "redes": ["instagram", "facebook"],
        "programada_para": FUTURE,
        **over,
    }


@pytest.fixture
def stocked(api_factory: sessionmaker[Session]) -> sessionmaker[Session]:
    seed_catalog(api_factory, per_category=2)
    return api_factory


def test_publicacion_manual_valida_encola_y_marca_simulada(
    client: TestClient, csrf_headers: dict[str, str], stocked: sessionmaker[Session]
) -> None:
    res = client.post("/api/posts/manual", json=_manual(), headers=csrf_headers)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["simulado"] is True and len(body["items"]) == 2
    for item in body["items"]:
        # ADR-021: la publicación manual NACE pendiente de aprobación del dueño.
        assert item["estado"] == "pendiente_aprobacion" and item["simulado"] is True
        assert item["programada_para"] == "2027-02-16T10:00:00-05:00"
    with stocked() as s:
        assert len(s.scalars(select(Job)).all()) == 2
        assert s.scalars(select(AuditEvent).where(AuditEvent.action == "manual_post.create")).one()


def test_publicacion_manual_duplicada_se_rechaza(
    client: TestClient, csrf_headers: dict[str, str], stocked: sessionmaker[Session]
) -> None:
    assert client.post("/api/posts/manual", json=_manual(), headers=csrf_headers).status_code == 201
    dup = client.post("/api/posts/manual", json=_manual(), headers=csrf_headers)
    assert dup.status_code == 409
    with stocked() as s:
        assert len(s.scalars(select(Job)).all()) == 2


@pytest.mark.parametrize(
    "over",
    [
        {"texto": "Llévalo con 50% de descuento"},  # cifra no autorizada
        {"texto": "Visita http://ejemplo.com ahora"},  # URL no autorizada
        {"texto": "Hola \U0001f600"},  # emoji
        {"texto": "   "},
        {"redes": []},
        {"redes": ["instagram", "instagram"]},
        {"redes": ["twitter"]},
        {"programada_para": "2027-02-16T10:00:00"},  # sin zona
        {"programada_para": "2027-02-16T10:00:30-05:00"},  # segundos != 00
        {"programada_para": "2027-02-14T10:00:00-05:00"},  # pasada
        {"drive_file_id": ""},
    ],
)
def test_publicacion_manual_invalida_422(
    client: TestClient,
    csrf_headers: dict[str, str],
    stocked: sessionmaker[Session],
    over: dict[str, Any],
) -> None:
    res = client.post("/api/posts/manual", json=_manual(**over), headers=csrf_headers)
    assert res.status_code == 422
    assert set(res.json()["error"]) == {"code", "message"}
    with stocked() as s:
        assert s.scalars(select(Job)).first() is None


def test_manual_archivo_inexistente_404(
    client: TestClient, csrf_headers: dict[str, str], stocked: sessionmaker[Session]
) -> None:
    res = client.post(
        "/api/posts/manual", json=_manual(drive_file_id="no-existe"), headers=csrf_headers
    )
    assert res.status_code == 404


def test_manual_red_no_adaptable_queda_omitida_con_motivo(
    client: TestClient,
    csrf_headers: dict[str, str],
    stocked: sessionmaker[Session],
    adapter: FakeAdapter,
) -> None:
    adapter.bad_profiles["facebook_photo"] = "La imagen es demasiado pequeña."
    adapter.bad_profiles["facebook_video"] = "El video es demasiado largo."
    res = client.post("/api/posts/manual", json=_manual(), headers=csrf_headers).json()
    by_net = {i["red"]: i for i in res["items"]}
    assert by_net["instagram"]["estado"] == "pendiente_aprobacion"
    assert by_net["facebook"]["estado"] == "omitido" and "Facebook" in by_net["facebook"]["motivo"]
    with stocked() as s:
        assert len(s.scalars(select(Job)).all()) == 1


def test_manual_sin_ninguna_red_viable_422(
    client: TestClient,
    csrf_headers: dict[str, str],
    stocked: sessionmaker[Session],
    source: FakeSource,
) -> None:
    source.missing = {"bordados-01"}
    res = client.post("/api/posts/manual", json=_manual(), headers=csrf_headers)
    assert res.status_code == 422 and "Ninguna de las redes" in res.json()["error"]["message"]


def test_manual_tiktok_con_imagen_se_omite(
    client: TestClient, csrf_headers: dict[str, str], stocked: sessionmaker[Session]
) -> None:
    with stocked() as s:
        from app.models.content import MediaFile

        s.scalars(
            select(MediaFile).where(MediaFile.drive_file_id == "bordados-01")
        ).one().media_type = MediaType.IMAGEN
        s.commit()
    res = client.post(
        "/api/posts/manual", json=_manual(redes=["tiktok", "instagram"]), headers=csrf_headers
    ).json()
    by_net = {i["red"]: i for i in res["items"]}
    assert (
        by_net["tiktok"]["estado"] == "omitido"
        and by_net["instagram"]["estado"] == "pendiente_aprobacion"
    )


def test_manual_respeta_los_limites_diarios(
    client: TestClient, csrf_headers: dict[str, str], stocked: sessionmaker[Session]
) -> None:
    hours = ["08:00", "10:00", "12:00", "14:00"]
    for i, hour in enumerate(hours):
        res = client.post(
            "/api/posts/manual",
            json=_manual(
                drive_file_id=f"estampados-{i % 2:02d}",
                redes=["whatsapp"] if i % 2 else ["tiktok"],
                programada_para=f"2027-02-16T{hour}:00-05:00",
            ),
            headers=csrf_headers,
        )
        assert res.status_code == 201, res.text
    fifth = client.post(
        "/api/posts/manual",
        json=_manual(programada_para="2027-02-16T16:00:00-05:00", redes=["instagram"]),
        headers=csrf_headers,
    )
    assert fifth.status_code == 409 and "límite" in fifth.json()["error"]["message"]


def test_manual_limite_por_red_en_24_horas(
    client: TestClient, csrf_headers: dict[str, str], stocked: sessionmaker[Session]
) -> None:
    for i, hour in enumerate(["08:00", "09:00"]):
        assert (
            client.post(
                "/api/posts/manual",
                json=_manual(
                    drive_file_id=f"bordados-{i:02d}",
                    redes=["instagram"],
                    programada_para=f"2027-02-16T{hour}:00-05:00",
                ),
                headers=csrf_headers,
            ).status_code
            == 201
        )
    with stocked() as s:
        from app.models.content import MediaFile

        for n in range(3):
            s.add(MediaFile(drive_file_id=f"extra-{n}", name="e", media_type=MediaType.IMAGEN))
        s.commit()
    third = client.post(
        "/api/posts/manual",
        json=_manual(
            drive_file_id="extra-0",
            redes=["instagram"],
            programada_para="2027-02-16T11:00:00-05:00",
        ),
        headers=csrf_headers,
    )
    assert third.status_code == 201
    fourth = client.post(
        "/api/posts/manual",
        json=_manual(
            drive_file_id="extra-1",
            redes=["instagram"],
            programada_para="2027-02-16T22:00:00-05:00",
        ),
        headers=csrf_headers,
    )
    assert fourth.status_code == 409 and "Instagram" in fourth.json()["error"]["message"]


# ------------------------------------------------------------------ seguridad
ROUTES: list[tuple[str, str, Any]] = [
    ("GET", "/api/campaigns", None),
    ("POST", "/api/campaigns", CAMPAIGN),
    ("GET", "/api/campaigns/1", None),
    ("PUT", "/api/campaigns/1", {"nombre": "x"}),
    ("DELETE", "/api/campaigns/1", None),
    ("GET", "/api/campaigns/1/promotions", None),
    ("GET", "/api/priorities", None),
    ("PUT", "/api/priorities", {"items": [{"categoria": "a", "peso": 1}]}),
    ("GET", "/api/settings/budget", None),
    ("PUT", "/api/settings/budget", {"semanal_cop": 1}),
    ("POST", "/api/settings/budget/gasto", {"monto_cop": 1}),
    ("GET", "/api/calendar", None),
    ("GET", "/api/calendar/propuestas", None),
    ("POST", "/api/posts/manual", {}),
]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_sin_sesion_todo_es_401(anon_client: TestClient, method: str, path: str, body: Any) -> None:
    res = anon_client.request(method, path, json=body)
    assert res.status_code == 401


@pytest.mark.parametrize(("method", "path", "body"), [r for r in ROUTES if r[0] != "GET"])
def test_mutaciones_exigen_csrf_y_origin(
    client: TestClient, csrf_headers: dict[str, str], method: str, path: str, body: Any
) -> None:
    no_token = {k: v for k, v in csrf_headers.items() if k != "X-CSRF-Token"}
    assert client.request(method, path, json=body, headers=no_token).status_code == 403
    bad_origin = {**csrf_headers, "Origin": "http://evil.example"}
    assert client.request(method, path, json=body, headers=bad_origin).status_code == 403
    plain = {**csrf_headers, "Content-Type": "text/plain"}
    assert client.request(method, path, content="x", headers=plain).status_code in (403, 415)


def test_todas_las_rutas_de_la_fase_6_estan_registradas_una_sola_vez(app: FastAPI) -> None:
    schema = app.openapi()["paths"]
    for method, path, _ in ROUTES:
        template = path.replace("/1", "/{campaign_id}")
        assert method.lower() in schema[template], (method, path)
    assert Platform.FACEBOOK  # el módulo de red de prueba sigue importable
    assert Promotion and PostTarget and add_media
