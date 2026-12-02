"""Correcciones del security-auditor: M1 a M5, B1 y B3 (sin red)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.models import ContentCategoryKey, CopyContext, FileMetadata, ProductInfo
from app.ai.prompts import build_copy_prompt
from app.core.http import SafeHttpClient
from app.fuentes import constants as k
from app.fuentes.copywriter import reference_text
from app.fuentes.downloader import DownloadError, MediaDownloader
from app.fuentes.media_hosts import is_allowed_media_host
from app.fuentes.parsers import parse_posts
from app.fuentes.repository import FuentesRepository
from app.fuentes.runtime import FuentesRuntime
from app.fuentes.service import RegisterRequest
from app.integrations.composio import constants as c
from app.media.workdir import WorkDir
from app.models.ai_analytics import AIGeneration
from app.models.config_models import Setting
from app.models.fuentes import FuenteAutorizada, FuenteLectura, FuentePublicacion
from app.models.publishing import Job
from tests.fuentes.fakes import PUBLIC_IP, FakeCdn, FakeScrape, make_jpeg
from tests.fuentes.test_pipeline import PRIVATE_TEXT, _publish_feed

IG_TOOL = c.SC_IG_POSTS
FB_URL = "https://scontent-bog1-1.xx.fbcdn.net/v/a.jpg"
IMG = "https://scontent-bog1-1.cdninstagram.com/v/a.jpg"
IMG2 = "https://scontent-bog1-1.cdninstagram.com/v/perfil.jpg"


# ------------------------------------------------------------------------------------- M1
def test_m1_sin_redirecciones_por_defecto_y_hosts_external_rechazados() -> None:
    assert k.DOWNLOAD_MAX_REDIRECTS == 0
    for host in ("scontent.external.fbcdn.net", "external.xx.fbcdn.net", "external-a.fbcdn.net"):
        assert not is_allowed_media_host(host, "FACEBOOK")
    assert is_allowed_media_host("scontent-bog1-1.xx.fbcdn.net", "FACEBOOK")


def _redirecting(
    tmp_path: Path, redirects: int, final: tuple[int, bytes] | None
) -> MediaDownloader:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host.startswith("external"):
            status, body = final or (200, make_jpeg())
            return httpx.Response(status, content=body)
        return httpx.Response(302, headers={"location": "https://external.xx.fbcdn.net/x.jpg"})

    def factory() -> SafeHttpClient:
        return SafeHttpClient(
            (),
            allowed_host_suffixes=k.CDN_SUFFIXES,
            resolver=lambda _h, _p: [PUBLIC_IP],
            transport=httpx.MockTransport(handle),
            max_redirects=redirects,
        )

    return MediaDownloader(WorkDir(tmp_path / "w"), factory)


@pytest.mark.parametrize("redirects", [0, 2])
def test_m1_redireccion_a_external_se_rechaza(tmp_path: Path, redirects: int) -> None:
    with pytest.raises(DownloadError) as exc:
        _redirecting(tmp_path, redirects, None).download(FB_URL, "FACEBOOK", "image")
    assert exc.value.codigo == "host_no_permitido"
    assert not list((tmp_path / "w").glob("*"))  # no quedó nada en disco


# ------------------------------------------------------------------------------------- M2
def test_m2_facebook_ignora_author_attached_post_y_foto_de_perfil() -> None:
    data = {
        "posts": [
            {
                "id": "own_1",
                "text": "propio",
                "image_url": IMG,
                "author": {"id": "999", "profile_picture": {"uri": IMG2}},
                "attached_post": {"id": "shared_9", "image_url": IMG2},
            },
            {"id": "shared_only", "attached_post": {"id": "9", "image_url": IMG2}},
            {"author": {"id": "999"}, "image_url": IMG},  # sin post_id: nunca author.id
            {"post_id": "own_2", "shared_post": {"hd_url": IMG2}, "profile_picture": {"uri": IMG2}},
        ]
    }
    posts = parse_posts("FACEBOOK", data)
    assert posts is not None
    assert [p.id_origen for p in posts] == ["own_1"]
    assert posts[0].media[0].url == IMG
    assert "999" not in {p.id_origen for p in posts}


def test_m2_facebook_no_usa_uri_de_respaldo() -> None:
    data = {"posts": [{"id": "a1", "page": {"uri": IMG2}}, {"id": "a2", "image_url": IMG}]}
    posts = parse_posts("FACEBOOK", data)
    assert posts is not None and [p.id_origen for p in posts] == ["a2"]


# ------------------------------------------------------------------------------------- M3
def _service_source(ready: FuentesRuntime) -> int:
    return ready.service.register(
        RegisterRequest("INSTAGRAM", "@ana.gomez", "Ana Gómez", "bordados", None, 30),
        session_ref=None,
    )


def test_m3_el_runner_revalida_los_topes_manuales(
    ready: FuentesRuntime, composio: FakeScrape, cdn: FakeCdn
) -> None:
    fuente = _service_source(ready)
    _publish_feed(composio, cdn, "C1")
    first = ready.runner.run_manual(fuente)
    assert first.ran and not first.stopped
    second = ready.runner.run_manual(fuente)  # menos de 6 h desde la lectura anterior
    assert second.stopped and second.reason == "demasiado_pronto"
    assert composio.count(IG_TOOL) == 1


def test_m3_el_runner_respeta_el_tope_de_5_manuales_al_dia(
    ready: FuentesRuntime, composio: FakeScrape
) -> None:
    fuente = _service_source(ready)
    now = ready.app.state.clock.now()
    with ready.app.state.session_factory() as session:
        for _ in range(5):
            session.add(
                FuenteLectura(
                    fuente_id=fuente,
                    herramienta="x",
                    origen="MANUAL",
                    iniciada_en=now,
                    resultado="OK",
                    items_recibidos=0,
                    costo_micro_usd=0,
                    mes_local="2027-02",
                )
            )
        session.commit()
    summary = ready.runner.run_manual(fuente)
    assert summary.stopped and summary.reason == "tope_diario_manual"
    assert composio.count(IG_TOOL) == 0


def test_m3_varios_post_seguidos_programan_una_sola_lectura(
    ready: FuentesRuntime,
    client: TestClient,
    csrf_headers: dict[str, str],
    register: Callable[..., Any],
) -> None:
    launched: list[int] = []
    ready.launcher = launched.append
    fuente = register().json()["id"]
    codes = [
        client.post(f"/api/fuentes/{fuente}/leer-ahora", headers=csrf_headers).status_code
        for _ in range(5)
    ]
    assert codes == [202, 409, 409, 409, 409]
    assert launched == [fuente]
    ready.manual_done(fuente)
    assert ready.launch_manual(fuente) is True


def test_m3_si_el_alta_falla_la_fuente_no_queda_bloqueada(
    ready: FuentesRuntime, register: Callable[..., Any]
) -> None:
    fuente = register().json()["id"]

    def _falla(_id: int) -> None:
        raise RuntimeError("scheduler caído")

    ready.launcher = _falla
    with pytest.raises(RuntimeError):
        ready.launch_manual(fuente)
    assert ready.manual_pending(fuente) is False
    launched: list[int] = []
    ready.launcher = launched.append
    assert ready.launch_manual(fuente) is True
    assert launched == [fuente]


# ------------------------------------------------------------------------------------- M4
def test_m4_las_piezas_de_fuente_esperan_aprobacion_aunque_la_global_este_apagada(
    ready: FuentesRuntime, register: Callable[..., Any], composio: FakeScrape, cdn: FakeCdn
) -> None:
    with ready.app.state.session_factory() as session:
        session.add(Setting(key="aprobacion_por_publicacion", value=False, description="prueba"))
        session.commit()
    assert not ready.app.state.automation.config.approval_required()
    assert register().status_code == 201
    _publish_feed(composio, cdn, "C1")
    assert ready.runner.run_daily().pieces_queued == 1
    with ready.app.state.session_factory() as session:
        jobs = list(session.scalars(select(Job)))
    assert jobs and {j.status.value for j in jobs} == {"PENDIENTE_APROBACION"}


# ------------------------------------------------------------------------------------- M5
def test_m5_el_texto_de_referencia_no_lleva_cuenta_nombre_etiqueta_ni_hashtags() -> None:
    raw = "Gracias @otra por ANA.GÓMEZ_1: Ana Gómez y María-Pérez #bordados #Familia banana tienda"
    text = reference_text(raw, ["ana.gomez_1", "Ana Gómez", "María Pérez", "Tienda Ana"])
    lowered = text.lower()
    for forbidden in ("ana", "gomez", "gómez", "maría", "pérez", "#", "@"):
        assert forbidden not in lowered.replace("banana", ""), forbidden
    assert "banana" in lowered  # no se destrozan palabras que solo contienen el fragmento
    assert "gracias" in lowered


def test_m5_el_registro_omite_la_referencia_y_otras_generaciones_no_cambian() -> None:
    product = ProductInfo(name="Línea de bordados", category=ContentCategoryKey.BORDADOS)
    secret = FileMetadata("Referencia", "contenido de origen SECRETO", omit_in_record=True)
    plain = FileMetadata("Archivo.jpg", "descripcion normal")
    hidden = build_copy_prompt(CopyContext(product=product, file_metadata=(secret,)))
    assert "SECRETO" in hidden.user and "SECRETO" not in hidden.record_text
    assert "[referencia omitida del registro]" in hidden.record_text
    shown = build_copy_prompt(CopyContext(product=product, file_metadata=(plain,)))
    assert shown.record_user is None and "descripcion normal" in shown.record_text
    assert shown.record_text == f"[{shown.version}]\n{shown.user}"


def test_m5_ai_generations_no_conserva_el_texto_de_origen(
    ready: FuentesRuntime, register: Callable[..., Any], composio: FakeScrape, cdn: FakeCdn
) -> None:
    assert register().status_code == 201
    _publish_feed(composio, cdn, "C1")
    assert ready.runner.run_daily().pieces_queued == 1
    with ready.app.state.session_factory() as session:
        prompts = [g.prompt for g in session.scalars(select(AIGeneration))]
    assert prompts and all(PRIVATE_TEXT not in p for p in prompts)
    assert any("[referencia omitida del registro]" in p for p in prompts)


# ------------------------------------------------------------------------------------- B1
def test_b1_la_pausa_global_del_duenio_detiene_la_lectura(
    ready: FuentesRuntime, register: Callable[..., Any], composio: FakeScrape, cdn: FakeCdn
) -> None:
    assert register().status_code == 201
    _publish_feed(composio, cdn, "C1")
    ready.app.state.automation.pause.pause(reason="prueba", actor="dueño")
    summary = ready.runner.run_daily()
    assert summary.stopped and summary.reason == "automatizacion_en_pausa"
    assert composio.count(IG_TOOL) == 0
    with ready.app.state.session_factory() as session:
        assert not list(session.scalars(select(FuentePublicacion)))


# ------------------------------------------------------------------------------------- B3
def test_b3_sha_exists_excluye_solo_las_descartadas(
    session_factory: sessionmaker[Session],
) -> None:
    now = datetime(2027, 2, 15, tzinfo=UTC)
    with session_factory() as session:
        source = FuenteAutorizada(
            red="INSTAGRAM",
            identificador="ana",
            permiso_otorgado_por="Ana",
            permiso_confirmado_en=now,
            declaracion_version="v1",
            categoria="bordados",
            redes_destino=["INSTAGRAM"],
            importar_desde=now,
            estado="ACTIVA",
            errores_seguidos=0,
        )
        session.add(source)
        session.flush()
        for number, estado in enumerate(("ERROR", "DESCARTADA")):
            session.add(
                FuentePublicacion(
                    fuente_id=source.id,
                    red="INSTAGRAM",
                    id_origen=f"X{number}",
                    tipo="IMAGEN",
                    num_elementos=1,
                    estado=estado,
                    intentos=0,
                    sha256_original=("a" if estado == "ERROR" else "b") * 64,
                )
            )
        session.commit()
        repo = FuentesRepository(session)
        assert repo.sha_exists("a" * 64, excluding=0) is True  # ERROR sigue contando
        assert repo.sha_exists("b" * 64, excluding=0) is False  # DESCARTADA no
