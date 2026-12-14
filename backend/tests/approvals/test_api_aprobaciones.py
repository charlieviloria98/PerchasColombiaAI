"""``/api/approvals`` (ADR-021): sesión, CSRF, Origin, formas, auditoría, edición, desactivar."""

from __future__ import annotations

import hashlib
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.approvals.runtime import ApprovalRuntime
from app.automation.engine import AutomationEngine
from app.core.clock import FixedClock
from app.models.audit import AuditEvent
from app.models.config_models import Setting
from app.models.enums import Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, Post

from .conftest import GOOD_TEXT, START, FakeMedia, FakePackages, FakeVerifier, seed_publication

OTHER_TEXT = "Uniformes bordados con tu logo, hechos con acabados de calidad para tu empresa."
JOB = "00000000-0000-0000-0000-000000000000"

READS = [
    ("GET", "/api/approvals"),
    ("GET", "/api/approvals/count"),
    ("GET", "/api/approvals/config"),
    ("GET", f"/api/approvals/{JOB}"),
    ("GET", f"/api/approvals/{JOB}/archivo"),
]
MUTATIONS = [
    ("POST", f"/api/approvals/{JOB}/approve", {}),
    ("POST", f"/api/approvals/{JOB}/reject", {"motivo": "x"}),
    ("PUT", f"/api/approvals/{JOB}/text", {"texto": "Texto nuevo para la publicación"}),
    ("POST", "/api/approvals/approve-batch", {"items": [{"id": JOB, "huella": "a" * 64}]}),
    ("POST", "/api/approvals/activar", {}),
    ("POST", "/api/approvals/desactivar", {"codigo": "1234"}),
]


def audit_actions(factory: sessionmaker[Session]) -> list[AuditEvent]:
    with factory() as s:
        return list(s.scalars(select(AuditEvent).order_by(AuditEvent.id)))


def job_status(factory: sessionmaker[Session], job_id: str) -> S:
    with factory() as s:
        job = s.get(Job, job_id)
        assert job is not None
        return job.status


# ================================================================== sesión, CSRF y Origin
@pytest.mark.parametrize(("method", "path"), READS)
def test_las_lecturas_sin_sesion_dan_401(anon_client: TestClient, method: str, path: str) -> None:
    response = anon_client.request(method, path)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "sesion_requerida"


@pytest.mark.parametrize(("method", "path", "body"), MUTATIONS)
def test_las_mutaciones_sin_sesion_dan_401(
    anon_client: TestClient, method: str, path: str, body: dict[str, object]
) -> None:
    assert anon_client.request(method, path, json=body).status_code == 401


@pytest.mark.parametrize(("method", "path", "body"), MUTATIONS)
def test_las_mutaciones_sin_csrf_o_con_origin_ajeno_se_rechazan(
    client: TestClient,
    csrf_headers: dict[str, str],
    method: str,
    path: str,
    body: dict[str, object],
) -> None:
    no_csrf = {k: v for k, v in csrf_headers.items() if k != "X-CSRF-Token"}
    assert client.request(method, path, json=body, headers=no_csrf).status_code == 403
    bad_csrf = {**csrf_headers, "X-CSRF-Token": "falso"}
    assert client.request(method, path, json=body, headers=bad_csrf).status_code == 403
    foreign = {**csrf_headers, "Origin": "http://evil.example"}
    assert client.request(method, path, json=body, headers=foreign).status_code == 403
    no_origin = {k: v for k, v in csrf_headers.items() if k != "Origin"}
    assert client.request(method, path, json=body, headers=no_origin).status_code == 403


def test_una_mutacion_rechazada_por_csrf_no_cambia_nada(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    foreign = {**csrf_headers, "Origin": "http://evil.example"}
    assert (
        client.post(
            f"/api/approvals/{job_id}/approve", json=_huella(client, job_id), headers=foreign
        ).status_code
        == 403
    )
    assert job_status(factory, job_id) is S.PENDIENTE_APROBACION


# ================================================================== lista y detalle
def test_la_lista_trae_la_vista_previa_por_red(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    tmp_path: Path,
) -> None:
    fb, post_id, _ = seed_publication(factory, engine, with_promotion=True)
    ig, _, _ = seed_publication(factory, engine, platform=Platform.INSTAGRAM, post_id=post_id)
    data = client.get("/api/approvals").json()
    assert set(data) == {"items", "total", "page", "page_size"} and data["total"] == 2
    by_net = {i["red"]: i for i in data["items"]}
    item = by_net["facebook"]
    assert item["id"] == fb and by_net["instagram"]["id"] == ig
    assert item["post_id"] == post_id == by_net["instagram"]["post_id"]
    assert item["estado"] == "pendiente_aprobacion"
    assert item["texto"] == GOOD_TEXT and item["hashtags"] == ["#Bordados", "#PerchasColombia"]
    assert item["titulo"] == "Bordado para mamá"
    assert item["campana"] == "Día de la Madre" and item["promocion"] == "Promo madres"
    assert item["programada_para"].endswith("-05:00") and item["simulado"] is True
    assert item["tipo_archivo"] == "imagen" and item["nombre_archivo"] == "bordado.jpg"
    assert item["miniatura_url"].startswith("/api/drive/files/drv-")  # mismo origen
    assert item["miniatura_url"].endswith("/thumbnail")
    assert item["archivo_url"] is None  # sin procesador multimedia conectado
    assert "campaña activa del mes" in item["motivo_eleccion"].lower()
    assert len(item["huella"]) == 64 and item["asistida"] is False
    assert client.get("/api/approvals/count").json() == {"pendientes": 2}
    assert client.get("/api/approvals", params={"page_size": 1}).json()["total"] == 2
    assert client.get("/api/approvals", params={"page_size": 0}).status_code == 422


def test_la_lista_solo_trae_pendientes(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    client.post(
        f"/api/approvals/{job_id}/approve", json=_huella(client, job_id), headers=csrf_headers
    )
    assert client.get("/api/approvals").json()["total"] == 0
    assert client.get("/api/approvals/count").json() == {"pendientes": 0}
    detail = client.get(f"/api/approvals/{job_id}").json()
    assert detail["estado"] == "programado"  # el detalle sigue disponible


def test_el_detalle_y_los_ids_invalidos(client: TestClient) -> None:
    assert client.get(f"/api/approvals/{JOB}").status_code == 404


def test_la_vista_previa_del_archivo_se_sirve_del_mismo_origen_y_se_verifica(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    tmp_path: Path,
) -> None:
    picture = tmp_path / "adaptada.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 64)
    sha = hashlib.sha256(picture.read_bytes()).hexdigest()
    job_id, post_id, _ = seed_publication(factory, engine, adapted_sha=sha)
    media.paths[(post_id, Platform.FACEBOOK)] = picture
    item = client.get(f"/api/approvals/{job_id}").json()
    assert item["archivo_url"] == f"/api/approvals/{job_id}/archivo"
    response = client.get(item["archivo_url"])
    assert response.status_code == 200 and response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n" + b"otro contenido")  # el archivo cambió
    changed = client.get(item["archivo_url"])
    assert changed.status_code == 409 and changed.json()["error"]["code"] == "archivo_cambio"


def test_sin_archivo_del_catalogo_el_tipo_sale_del_archivo_adaptado(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    tmp_path: Path,
) -> None:
    """Piezas de Fuentes autorizadas: no tienen ``media_id``. Antes el tipo llegaba vacío y el
    panel pintaba el video como imagen («No se pudo cargar la vista previa»)."""
    clip = tmp_path / "adaptada.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"x" * 64)
    job_id, post_id, _ = seed_publication(factory, engine, adapted_sha=None)
    with factory() as s:
        post = s.get(Post, post_id)
        assert post is not None
        post.media_id = None
        s.commit()
    media.paths[(post_id, Platform.FACEBOOK)] = clip
    item = client.get(f"/api/approvals/{job_id}").json()
    assert item["tipo_archivo"] == "video"
    assert item["archivo_url"] == f"/api/approvals/{job_id}/archivo"
    response = client.get(item["archivo_url"])
    assert response.status_code == 200 and response.headers["content-type"] == "video/mp4"
    media.paths.pop((post_id, Platform.FACEBOOK))  # sin archivo adaptado: tipo desconocido
    assert client.get(f"/api/approvals/{job_id}").json()["tipo_archivo"] is None


def test_la_vista_previa_rechaza_tipos_desconocidos(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    tmp_path: Path,
) -> None:
    job_id, post_id, _ = seed_publication(factory, engine, adapted_sha=None)
    script = tmp_path / "x.html"
    script.write_text("<script>alert(1)</script>")
    media.paths[(post_id, Platform.FACEBOOK)] = script
    assert client.get(f"/api/approvals/{job_id}/archivo").status_code == 404


def _huella(client: TestClient, job_id: str) -> dict[str, str]:
    """F-06: aprobar exige la huella que vio el dueño (la de la vista previa)."""
    shown = client.get(f"/api/approvals/{job_id}")
    return {"huella": shown.json()["huella"] if shown.status_code == 200 else "a" * 64}


# ================================================================== aprobar y rechazar
def test_aprobar_guarda_la_huella_y_audita_quien_y_cuando(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    shown = client.get(f"/api/approvals/{job_id}").json()["huella"]
    response = client.post(
        f"/api/approvals/{job_id}/approve", json={"huella": shown}, headers=csrf_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {"id": job_id, "estado": "programado", "huella": shown, "paquete": None}
    (event,) = [e for e in audit_actions(factory) if e.action == "approval.approved"]
    assert event.actor == "panel" and event.entity_id == job_id and event.created_at == START
    assert (event.payload or {})["huella"] == shown
    assert (event.payload or {})["sesion"]  # identificador público de la sesión del dueño
    assert (event.payload or {})["sesion"] != ""


def test_aprobar_con_una_huella_vieja_da_409_y_no_aprueba(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    response = client.post(
        f"/api/approvals/{job_id}/approve", json={"huella": "f" * 64}, headers=csrf_headers
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "contenido_cambio"
    assert job_status(factory, job_id) is S.PENDIENTE_APROBACION
    bad = client.post(
        f"/api/approvals/{job_id}/approve", json={"huella": "no-es-hash"}, headers=csrf_headers
    )
    assert bad.status_code == 422


def test_aprobar_dos_veces_o_algo_inexistente(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    assert (
        client.post(
            f"/api/approvals/{job_id}/approve", json=_huella(client, job_id), headers=csrf_headers
        ).status_code
        == 200
    )
    again = client.post(
        f"/api/approvals/{job_id}/approve", json=_huella(client, job_id), headers=csrf_headers
    )
    assert again.status_code == 409 and again.json()["error"]["code"] == "estado_invalido"
    missing = client.post(
        f"/api/approvals/{JOB}/approve", json={"huella": "a" * 64}, headers=csrf_headers
    )
    assert missing.status_code == 404


def test_rechazar_con_motivo_omite_y_audita(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    response = client.post(
        f"/api/approvals/{job_id}/reject",
        json={"motivo": "No va con la campaña"},
        headers=csrf_headers,
    )
    assert response.status_code == 200 and response.json() == {"id": job_id, "estado": "omitido"}
    (event,) = [e for e in audit_actions(factory) if e.action == "approval.rejected"]
    assert (event.payload or {})["motivo"] == "No va con la campaña"
    assert (event.payload or {})["huella"] and (event.payload or {})["sesion"]
    assert job_status(factory, job_id) is S.OMITIDO
    # el motivo es opcional
    other, _, _ = seed_publication(factory, engine)
    assert (
        client.post(f"/api/approvals/{other}/reject", json={}, headers=csrf_headers).status_code
        == 200
    )


def test_aprobar_en_lote_exige_la_huella_de_cada_elemento(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    a, _, _ = seed_publication(factory, engine)
    b, _, _ = seed_publication(factory, engine)
    c, _, _ = seed_publication(factory, engine)
    ha = client.get(f"/api/approvals/{a}").json()["huella"]
    hb = client.get(f"/api/approvals/{b}").json()["huella"]
    # sin huella no hay lote
    no_hash = client.post(
        "/api/approvals/approve-batch", json={"items": [{"id": a}]}, headers=csrf_headers
    )
    assert no_hash.status_code == 422
    # cada elemento con su huella; la de C es ajena (la de A): C no se aprueba
    response = client.post(
        "/api/approvals/approve-batch",
        json={"items": [{"id": a, "huella": ha}, {"id": b, "huella": hb}, {"id": c, "huella": ha}]},
        headers=csrf_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["aprobadas"] == 2
    by_id = {r["id"]: r for r in body["resultados"]}
    assert by_id[a]["aprobada"] and by_id[b]["aprobada"]
    assert not by_id[c]["aprobada"] and "cambió" in by_id[c]["error"]
    assert job_status(factory, c) is S.PENDIENTE_APROBACION
    approved = [e for e in audit_actions(factory) if e.action == "approval.approved"]
    assert {e.entity_id: (e.payload or {})["huella"] for e in approved} == {a: ha, b: hb}


# ================================================================== editar el texto
def test_editar_el_texto_valido_lo_guarda_y_sigue_pendiente(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    job_id, post_id, _ = seed_publication(factory, engine)
    old = client.get(f"/api/approvals/{job_id}").json()["huella"]
    new_text = OTHER_TEXT
    response = client.put(
        f"/api/approvals/{job_id}/text", json={"texto": new_text}, headers=csrf_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["item"]["texto"] == new_text and body["item"]["estado"] == "pendiente_aprobacion"
    assert body["item"]["huella"] != old and "Guardamos el texto" in body["mensaje"]
    with factory() as s:  # el texto del post compartido NO cambia: es el de ESTA red
        assert s.get(Post, post_id).caption == GOOD_TEXT  # type: ignore[union-attr]
    (event,) = [e for e in audit_actions(factory) if e.action == "approval.text_edited"]
    assert (event.payload or {})["huella"] == body["item"]["huella"]


@pytest.mark.parametrize(
    "bad_text",
    [
        "Por 45000 pesos tienes tu prenda bordada con tu logo",  # dinero inventado
        "Gran promoción de bordados para tu empresa y tu equipo",  # promoción no autorizada
        "Bordados gratis para tu empresa y tu equipo completo",
    ],
)
def test_un_texto_que_el_validador_rechaza_no_se_guarda_y_explica_por_que(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
    bad_text: str,
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    before = client.get(f"/api/approvals/{job_id}").json()
    response = client.put(
        f"/api/approvals/{job_id}/text", json={"texto": bad_text}, headers=csrf_headers
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "texto_rechazado"
    assert "no pasó la revisión de contenido" in error["message"]
    assert "No se guardó" in error["message"]
    assert "DINERO:" not in error["message"] and "AFIRMACION:" not in error["message"]
    assert client.get(f"/api/approvals/{job_id}").json() == before  # nada cambió
    assert not [e for e in audit_actions(factory) if e.action == "approval.text_edited"]


def test_editar_el_texto_de_algo_aprobado_lo_devuelve_a_pendiente(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    client.post(
        f"/api/approvals/{job_id}/approve", json=_huella(client, job_id), headers=csrf_headers
    )
    response = client.put(
        f"/api/approvals/{job_id}/text",
        json={"texto": OTHER_TEXT},
        headers=csrf_headers,
    )
    assert response.status_code == 200
    assert "debe aprobarla de nuevo" in response.json()["mensaje"]
    assert job_status(factory, job_id) is S.PENDIENTE_APROBACION


def test_editar_lo_terminado_da_409_y_el_texto_vacio_422(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    assert (
        client.put(
            f"/api/approvals/{job_id}/text", json={"texto": ""}, headers=csrf_headers
        ).status_code
        == 422
    )
    client.post(f"/api/approvals/{job_id}/reject", json={}, headers=csrf_headers)
    done = client.put(
        f"/api/approvals/{job_id}/text",
        json={"texto": OTHER_TEXT},
        headers=csrf_headers,
    )
    assert done.status_code == 409


# ================================================================== WhatsApp y TikTok (asistidos)
@pytest.mark.parametrize("platform", [Platform.WHATSAPP, Platform.TIKTOK])
def test_el_paquete_asistido_se_deja_listo_solo_tras_aprobar(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    packages: FakePackages,
    csrf_headers: dict[str, str],
    platform: Platform,
) -> None:
    job_id, _, _ = seed_publication(factory, engine, platform=platform)
    item = client.get(f"/api/approvals/{job_id}").json()
    folder = "Para WhatsApp" if platform is Platform.WHATSAPP else "Para TikTok"
    assert item["asistida"] is True and item["carpeta_asistida"] == folder
    assert packages.delivered == []  # ni al listar, ni al mirar el detalle
    client.put(
        f"/api/approvals/{job_id}/text",
        json={"texto": OTHER_TEXT},
        headers=csrf_headers,
    )
    assert packages.delivered == []  # ni al editar
    client.post(f"/api/approvals/{job_id}/reject", json={}, headers=csrf_headers)
    assert packages.delivered == []  # ni al rechazar
    other, _, _ = seed_publication(factory, engine, platform=platform)
    response = client.post(
        f"/api/approvals/{other}/approve", json=_huella(client, other), headers=csrf_headers
    )
    assert response.status_code == 200
    assert response.json()["paquete"] == {
        "carpeta": folder,
        "entregado": True,
        "detalle": f"El paquete quedó listo en la carpeta «{folder}» de Drive.",
    }
    (package,) = packages.delivered
    assert package.job_id == other and package.folder == folder and package.text == GOOD_TEXT
    entregas = [e for e in audit_actions(factory) if e.action == "approval.package"]
    assert len(entregas) == 1 and (entregas[0].payload or {})["entregado"] is True


def test_sin_adaptador_de_carpetas_el_paquete_no_se_entrega_y_se_explica(
    client: TestClient,
    app: object,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    runtime: ApprovalRuntime,
    csrf_headers: dict[str, str],
) -> None:
    from app.approvals.ports import NullAssistedPackagePort

    runtime.packages = NullAssistedPackagePort()
    job_id, _, _ = seed_publication(factory, engine, platform=Platform.WHATSAPP)
    body = client.post(
        f"/api/approvals/{job_id}/approve", json=_huella(client, job_id), headers=csrf_headers
    ).json()
    assert (
        body["paquete"]["entregado"] is False
        and "aún no está conectada" in body["paquete"]["detalle"]
    )
    assert job_status(factory, job_id) is S.PROGRAMADO  # la aprobación sí quedó


def test_si_falla_la_entrega_la_aprobacion_se_mantiene_y_se_avisa(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    packages: FakePackages,
    csrf_headers: dict[str, str],
) -> None:
    packages.fail = True
    job_id, _, _ = seed_publication(factory, engine, platform=Platform.TIKTOK)
    body = client.post(
        f"/api/approvals/{job_id}/approve", json=_huella(client, job_id), headers=csrf_headers
    ).json()
    assert (
        body["paquete"]["entregado"] is False
        and "No se pudo dejar el paquete" in body["paquete"]["detalle"]
    )


# ================================================================== desactivar la aprobación
def stored_value(factory: sessionmaker[Session]) -> object:
    with factory() as s:
        row = s.get(Setting, "aprobacion_por_publicacion")
        return None if row is None else row.value


def test_la_aprobacion_esta_activa_por_defecto(client: TestClient) -> None:
    assert client.get("/api/approvals/config").json() == {
        "activa": True,
        "desactivar_disponible": False,
    }
    assert client.get("/api/settings").json()["settings"]["aprobacion_por_publicacion"] is True


def test_desactivar_sin_codigo_de_confirmacion_se_rechaza_con_409(
    client: TestClient, factory: sessionmaker[Session], csrf_headers: dict[str, str]
) -> None:
    for body in ({}, {"codigo": "1234"}, {"codigo": ""}):
        response = client.post("/api/approvals/desactivar", json=body, headers=csrf_headers)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "requiere_codigo_confirmacion"
        assert "código de confirmación" in response.json()["error"]["message"]
    assert stored_value(factory) in (None, True)
    assert client.get("/api/approvals/config").json()["activa"] is True
    refused = [e for e in audit_actions(factory) if e.action == "approval.setting.disable_refused"]
    assert len(refused) == 3


def test_el_ajuste_generico_tampoco_permite_apagarla(
    client: TestClient, factory: sessionmaker[Session], csrf_headers: dict[str, str]
) -> None:
    response = client.put(
        "/api/settings/aprobacion_por_publicacion", json={"valor": False}, headers=csrf_headers
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "requiere_codigo_confirmacion"
    assert client.get("/api/approvals/config").json()["activa"] is True


def test_con_el_codigo_correcto_se_desactiva_y_queda_auditado(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    runtime: ApprovalRuntime,
    csrf_headers: dict[str, str],
) -> None:
    verifier = FakeVerifier()
    runtime.confirmation = verifier
    assert client.get("/api/approvals/config").json()["desactivar_disponible"] is True
    wrong = client.post("/api/approvals/desactivar", json={"codigo": "0000"}, headers=csrf_headers)
    assert wrong.status_code == 428 and wrong.json()["error"]["code"] == "confirmacion_requerida"
    missing = client.post("/api/approvals/desactivar", json={}, headers=csrf_headers)
    assert missing.status_code == 428
    assert client.get("/api/approvals/config").json()["activa"] is True
    ok = client.post("/api/approvals/desactivar", json={"codigo": "1234"}, headers=csrf_headers)
    assert ok.status_code == 200 and ok.json()["activa"] is False
    assert verifier.calls[-1] == ("1234", "desactivar_aprobacion")  # sesion ligada (F-08)
    (event,) = [e for e in audit_actions(factory) if e.action == "approval.setting.disabled"]
    assert (event.payload or {})["antes"] is True and (event.payload or {})["despues"] is False
    assert (event.payload or {})["sesion"]
    # con el ajuste apagado, lo nuevo nace PROGRAMADO (flujo anterior) y se puede volver a activar
    job_id, _, _ = seed_publication(factory, engine, key="sin-aprobacion")
    assert job_status(factory, job_id) is S.PROGRAMADO
    back = client.post("/api/approvals/activar", json={}, headers=csrf_headers)
    assert back.status_code == 200 and back.json()["activa"] is True
    assert [e.action for e in audit_actions(factory)].count("approval.setting.enabled") == 1


def test_el_simulador_tambien_exige_aprobacion(
    client: TestClient, factory: sessionmaker[Session], engine: AutomationEngine
) -> None:
    assert engine.config.real_mode() is False  # modo simulador
    job_id, _, _ = seed_publication(factory, engine)
    assert job_status(factory, job_id) is S.PENDIENTE_APROBACION
    assert client.get(f"/api/approvals/{job_id}").json()["simulado"] is True


def test_aprobado_por_la_api_se_publica_en_el_simulador(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    clock: FixedClock,
    csrf_headers: dict[str, str],
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    assert engine.worker.run_pending() == []
    client.post(
        f"/api/approvals/{job_id}/approve", json=_huella(client, job_id), headers=csrf_headers
    )
    clock.set(START + timedelta(hours=3))
    (result,) = engine.worker.run_pending()
    assert result.outcome == "PUBLICADO"
    assert client.get("/api/posts").json()["items"][0]["estado"] == "publicado"


def test_F06_aprobar_sin_huella_422(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    csrf_headers: dict[str, str],
) -> None:
    job_id, _, _ = seed_publication(factory, engine)
    response = client.post(f"/api/approvals/{job_id}/approve", json={}, headers=csrf_headers)
    assert response.status_code == 422
    assert job_status(factory, job_id) is S.PENDIENTE_APROBACION
