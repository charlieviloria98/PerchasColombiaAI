"""Música de fondo en «Por aprobar» (``PUT /api/approvals/{id}/musica``) y ``/api/musica``."""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api import music as music_api
from app.approvals.runtime import ApprovalRuntime
from app.automation.engine import AutomationEngine
from app.core.clock import FixedClock
from app.core.errors import ConflictError
from app.media.music import AudioFormat, AudioInfo, MusicProcessor
from app.models.audit import AuditEvent
from app.models.content import MediaFile
from app.models.enums import MediaType, Platform
from app.models.enums import PublishStatus as S
from app.models.publishing import Job, Post
from app.music import library as library_module
from app.music.library import MusicLibrary, Song
from app.music.mixing import MixResult
from app.services import approval_music_service

from .conftest import START, FakeMedia, FakePackages, seed_publication

BASE = "c" * 64
FB = Platform.FACEBOOK.value
MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x11" * 2000


class FakeProcessor(MusicProcessor):
    """Sin FFmpeg: «limpiar» es copiar y la duración es fija."""

    def normalize(self, source: Path, fmt: AudioFormat, dest: Path) -> AudioInfo:
        dest.write_bytes(source.read_bytes())
        return AudioInfo(fmt, "mp3", 3.0, dest.stat().st_size)


class FakeMusic:
    """``BackgroundMusicPort`` de prueba: anota las mezclas y conoce qué copias son videos."""

    def __init__(self, library: MusicLibrary) -> None:
        self._turn = threading.Lock()
        self._library = library
        self.videos: set[str] = {BASE}
        self.mixes: list[tuple[str, str, int, bool, str | None]] = []

    @property
    def library(self) -> MusicLibrary:
        return self._library

    def is_video(self, sha256: str) -> bool:
        return sha256 in self.videos

    @property
    def turn(self) -> threading.Lock:
        return self._turn

    def discard(self, sha256: str) -> None:
        self.videos.discard(sha256)

    def mix(
        self,
        base_sha256: str,
        song: Song,
        *,
        profile_key: str | None,
        volume: int,
        keep_original: bool,
    ) -> MixResult:
        self.mixes.append((base_sha256, song.id, volume, keep_original, profile_key))
        digest = hashlib.sha256(
            f"{base_sha256}{song.id}{volume}{keep_original}".encode()
        ).hexdigest()
        self.videos.add(digest)
        return MixResult(digest, 1234)


@pytest.fixture
def library(tmp_path: Path, clock: FixedClock) -> MusicLibrary:
    return MusicLibrary(tmp_path / "musica", FakeProcessor(), clock)


@pytest.fixture
def music(library: MusicLibrary) -> FakeMusic:
    return FakeMusic(library)


@pytest.fixture
def runtime(media: FakeMedia, packages: FakePackages, music: FakeMusic) -> ApprovalRuntime:
    return ApprovalRuntime(media=media, packages=packages, music=music)


@pytest.fixture
def app(app: FastAPI, library: MusicLibrary) -> FastAPI:
    app.state.music_library = library
    app.include_router(music_api.router)
    return app


def seed_video(
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    tmp_path: Path,
    *,
    platform: Platform = Platform.FACEBOOK,
    post_id: int | None = None,
) -> tuple[str, int]:
    job_id, post_id, _ = seed_publication(
        factory, engine, platform=platform, post_id=post_id, adapted_sha=BASE
    )
    with factory() as s:
        post = s.get(Post, post_id)
        assert post is not None and post.media_id is not None
        mf = s.get(MediaFile, post.media_id)
        assert mf is not None
        mf.media_type = MediaType.VIDEO
        extra = dict(post.extra or {})
        redes = {k: dict(v) for k, v in extra["redes"].items()}
        for meta in redes.values():
            meta["perfil"] = "facebook_video"
        extra["redes"] = redes
        post.extra = extra
        s.commit()
    video = tmp_path / f"{platform.value}.mp4"
    video.write_bytes(b"video")
    media.paths[(post_id, platform)] = video
    return job_id, post_id


def add_song(library: MusicLibrary, name: str = "Cumbia alegre.mp3", body: bytes = MP3) -> Song:
    import io

    return library.add(io.BytesIO(body), name)


def red_meta(factory: sessionmaker[Session], post_id: int, red: str) -> dict[str, object]:
    with factory() as s:
        post = s.get(Post, post_id)
        assert post is not None and isinstance(post.extra, dict)
        meta: dict[str, object] = post.extra["redes"][red]
        return meta


def upload_headers(headers: dict[str, str]) -> dict[str, str]:
    """Sin ``Content-Type`` fijo: el cliente pone el de multipart."""
    return {k: v for k, v in headers.items() if k != "Content-Type"}


def put_music(
    client: TestClient, headers: dict[str, str], job_id: str, body: dict[str, object]
) -> tuple[int, dict[str, object]]:
    r = client.put(f"/api/approvals/{job_id}/musica", json=body, headers=headers)
    return r.status_code, r.json()


# ================================================================== seguridad
def test_sin_sesion_no_se_toca_la_musica(anon_client: TestClient) -> None:
    assert anon_client.put(f"/api/approvals/{'0' * 36}/musica", json={}).status_code == 401
    assert anon_client.get("/api/musica").status_code == 401
    assert anon_client.post("/api/musica", files={"archivo": ("a.mp3", MP3)}).status_code == 401
    assert anon_client.delete(f"/api/musica/{'a' * 64}").status_code == 401


def test_sin_csrf_no_se_pone_musica_ni_se_sube_una_cancion(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    library: MusicLibrary,
    tmp_path: Path,
) -> None:
    job_id, post_id = seed_video(factory, engine, media, tmp_path)
    song = add_song(library)
    no_csrf = {k: v for k, v in csrf_headers.items() if k != "X-CSRF-Token"}
    code, _ = put_music(client, no_csrf, job_id, {"cancion_id": song.id})
    assert code == 403
    assert red_meta(factory, post_id, FB)["adaptacion"] == {"sha256": BASE}
    r = client.post(
        "/api/musica", files={"archivo": ("a.mp3", MP3)}, headers=upload_headers(no_csrf)
    )
    assert r.status_code == 403


# ================================================================== poner, cambiar y quitar
def test_poner_musica_cambia_la_copia_y_la_huella_sin_aprobar(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    music: FakeMusic,
    packages: FakePackages,
    library: MusicLibrary,
    tmp_path: Path,
) -> None:
    job_id, post_id = seed_video(factory, engine, media, tmp_path)
    before = client.get(f"/api/approvals/{job_id}").json()
    assert before["musica_disponible"] is True and before["musica"] is None
    song = add_song(library)
    code, data = put_music(
        client,
        csrf_headers,
        job_id,
        {"cancion_id": song.id, "volumen": 35, "conservar_audio": False},
    )
    assert code == 200, data
    item = data["item"]
    assert isinstance(item, dict)
    assert item["musica"] == {
        "cancion_id": song.id,
        "nombre": "Cumbia alegre",
        "volumen": 35,
        "conservar_audio": False,
    }
    assert item["huella"] != before["huella"]
    assert item["estado"] == "pendiente_aprobacion"
    assert "Cumbia alegre" in str(data["mensaje"])
    assert music.mixes == [(BASE, song.id, 35, False, "facebook_video")]
    meta = red_meta(factory, post_id, FB)
    new_sha = music.mixes and meta["adaptacion"]
    assert isinstance(new_sha, dict) and new_sha["sha256"] != BASE
    assert meta["musica"]["base_sha256"] == BASE  # type: ignore[index]
    # las otras redes del mismo post no cambian
    assert red_meta(factory, post_id, Platform.INSTAGRAM.value)["adaptacion"] == {"sha256": BASE}
    assert packages.retired == [job_id]
    with factory() as s:
        actions = [e.action for e in s.scalars(select(AuditEvent))]
    assert "approval.music" in actions


def test_cambiar_de_cancion_parte_siempre_de_la_copia_sin_musica(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    music: FakeMusic,
    library: MusicLibrary,
    tmp_path: Path,
) -> None:
    job_id, post_id = seed_video(factory, engine, media, tmp_path)
    first = add_song(library, "uno.mp3")
    second = add_song(library, "dos.mp3", MP3 + b"\x22")
    assert put_music(client, csrf_headers, job_id, {"cancion_id": first.id})[0] == 200
    assert put_music(client, csrf_headers, job_id, {"cancion_id": second.id})[0] == 200
    assert [m[0] for m in music.mixes] == [BASE, BASE]
    meta = red_meta(factory, post_id, FB)
    assert meta["musica"]["cancion_id"] == second.id  # type: ignore[index]


def test_quitar_la_musica_vuelve_a_la_copia_original(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    library: MusicLibrary,
    tmp_path: Path,
) -> None:
    job_id, post_id = seed_video(factory, engine, media, tmp_path)
    original = client.get(f"/api/approvals/{job_id}").json()["huella"]
    song = add_song(library)
    put_music(client, csrf_headers, job_id, {"cancion_id": song.id})
    code, data = put_music(client, csrf_headers, job_id, {"cancion_id": None})
    assert code == 200
    item = data["item"]
    assert isinstance(item, dict)
    assert item["musica"] is None and item["huella"] == original
    meta = red_meta(factory, post_id, FB)
    assert meta["adaptacion"] == {"sha256": BASE} and "musica" not in meta
    code, data = put_music(client, csrf_headers, job_id, {"cancion_id": None})
    assert code == 200 and "no tenía" in str(data["mensaje"])


def test_si_ya_estaba_aprobada_vuelve_a_pedir_aprobacion(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    library: MusicLibrary,
    tmp_path: Path,
) -> None:
    job_id, _ = seed_video(factory, engine, media, tmp_path)
    huella = client.get(f"/api/approvals/{job_id}").json()["huella"]
    r = client.post(
        f"/api/approvals/{job_id}/approve", json={"huella": huella}, headers=csrf_headers
    )
    assert r.status_code == 200
    with factory() as s:
        job = s.get(Job, job_id)
        assert job is not None and job.status is not S.PENDIENTE_APROBACION
    song = add_song(library)
    code, data = put_music(client, csrf_headers, job_id, {"cancion_id": song.id})
    assert code == 200
    assert "aprobarla de nuevo" in str(data["mensaje"])
    with factory() as s:
        job = s.get(Job, job_id)
        assert job is not None and job.status is S.PENDIENTE_APROBACION
        assert (job.payload or {}).get("aprobacion") is None


# ================================================================== errores
def test_solo_videos_y_solo_canciones_de_la_biblioteca(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    music: FakeMusic,
    library: MusicLibrary,
    tmp_path: Path,
) -> None:
    job_id, _ = seed_video(factory, engine, media, tmp_path)
    assert put_music(client, csrf_headers, job_id, {"cancion_id": "x"})[0] == 422
    code, data = put_music(client, csrf_headers, job_id, {"cancion_id": "a" * 64})
    assert code == 404
    song = add_song(library)
    assert put_music(client, csrf_headers, job_id, {"cancion_id": song.id, "volumen": 0})[0] == 422
    assert put_music(client, csrf_headers, job_id, {"cancion_id": song.id, "otro": 1})[0] == 422
    music.videos.clear()  # la copia es una imagen (o ya no está)
    code, data = put_music(client, csrf_headers, job_id, {"cancion_id": song.id})
    assert code == 422 and data["error"]["code"] == "no_es_video"  # type: ignore[index]
    assert music.mixes == []


def test_una_imagen_no_ofrece_musica(
    client: TestClient,
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    tmp_path: Path,
) -> None:
    job_id, post_id, _ = seed_publication(factory, engine)
    image = tmp_path / "foto.jpg"
    image.write_bytes(b"jpg")
    media.paths[(post_id, Platform.FACEBOOK)] = image
    assert client.get(f"/api/approvals/{job_id}").json()["musica_disponible"] is False


def test_sin_servicio_de_musica_responde_no_disponible(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    runtime: ApprovalRuntime,
    tmp_path: Path,
) -> None:
    job_id, _ = seed_video(factory, engine, media, tmp_path)
    runtime.music = None
    assert client.get(f"/api/approvals/{job_id}").json()["musica_disponible"] is False
    code, data = put_music(client, csrf_headers, job_id, {"cancion_id": None})
    assert code == 409 and data["error"]["code"] == "musica_no_disponible"  # type: ignore[index]


def test_una_publicacion_rechazada_ya_no_cambia_de_musica(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    music: FakeMusic,
    library: MusicLibrary,
    tmp_path: Path,
) -> None:
    job_id, _ = seed_video(factory, engine, media, tmp_path)
    assert (
        client.post(f"/api/approvals/{job_id}/reject", json={}, headers=csrf_headers).status_code
        == 200
    )
    song = add_song(library)
    assert put_music(client, csrf_headers, job_id, {"cancion_id": song.id})[0] == 409
    assert music.mixes == []


# ================================================================== biblioteca por la API
def test_subir_listar_escuchar_y_quitar_canciones(
    client: TestClient, csrf_headers: dict[str, str], library: MusicLibrary
) -> None:
    r = client.post(
        "/api/musica",
        files={"archivo": ("Vallenato.mp3", MP3, "audio/mpeg")},
        headers=upload_headers(csrf_headers),
    )
    assert r.status_code == 201, r.text
    song = r.json()
    assert song["nombre"] == "Vallenato" and song["formato"] == "mp3"
    listing = client.get("/api/musica").json()
    assert [s["id"] for s in listing["items"]] == [song["id"]]
    assert listing["max_bytes"] == library.max_bytes
    audio = client.get(song["audio_url"])
    assert audio.status_code == 200 and audio.content == MP3
    assert audio.headers["content-type"].startswith("audio/mpeg")
    assert client.delete(f"/api/musica/{song['id']}", headers=csrf_headers).status_code == 204
    assert client.get("/api/musica").json()["items"] == []
    assert client.get(song["audio_url"]).status_code == 404


def test_la_api_rechaza_lo_que_no_es_musica(
    client: TestClient, csrf_headers: dict[str, str]
) -> None:
    r = client.post(
        "/api/musica",
        files={"archivo": ("foto.mp3", b"\xff\xd8\xff\xe0JFIF")},
        headers=upload_headers(csrf_headers),
    )
    assert r.status_code == 422
    assert client.get("/api/musica").json()["items"] == []
    assert client.get("/api/musica/..%2F..%2Fsecret/audio").status_code in (404, 422)


def test_sin_biblioteca_la_api_responde_no_disponible(client: TestClient, app: FastAPI) -> None:
    app.state.music_library = None
    r = client.get("/api/musica")
    assert r.status_code == 409 and r.json()["error"]["code"] == "musica_no_disponible"
    assert START  # (fecha fija de las aprobaciones)


def test_al_cambiar_de_cancion_se_borra_la_copia_anterior_y_nunca_la_original(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    music: FakeMusic,
    library: MusicLibrary,
    tmp_path: Path,
) -> None:
    fb, post_id = seed_video(factory, engine, media, tmp_path)
    ig, _ = seed_video(
        factory, engine, media, tmp_path, platform=Platform.INSTAGRAM, post_id=post_id
    )
    song = add_song(library)
    for job_id in (fb, ig):  # misma copia base y misma mezcla: las dos redes comparten el archivo
        assert put_music(client, csrf_headers, job_id, {"cancion_id": song.id})[0] == 200
    assert len(music.videos) == 2
    assert put_music(client, csrf_headers, fb, {"cancion_id": None})[0] == 200
    assert len(music.videos) == 2, "Instagram todavía la usa"
    assert put_music(client, csrf_headers, ig, {"cancion_id": None})[0] == 200
    assert music.videos == {BASE}


def test_si_el_motor_toma_el_trabajo_durante_la_mezcla_no_cambia_nada(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    music: FakeMusic,
    library: MusicLibrary,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id, post_id = seed_video(factory, engine, media, tmp_path)
    song = add_song(library)
    real_mix = music.mix

    def mix_and_claim(*args: Any, **kwargs: Any) -> MixResult:
        result = real_mix(*args, **kwargs)
        with factory() as s:
            job = s.get(Job, job_id)
            assert job is not None
            job.status = S.PROCESANDO
            s.commit()
        return result

    monkeypatch.setattr(music, "mix", mix_and_claim)
    code, data = put_music(client, csrf_headers, job_id, {"cancion_id": song.id})
    assert code == 409 and data["error"]["code"] == "en_proceso"  # type: ignore[index]
    meta = red_meta(factory, post_id, FB)
    assert meta["adaptacion"] == {"sha256": BASE} and "musica" not in meta
    assert music.videos == {BASE}, "la mezcla sin uso se borra"


def test_solo_una_mezcla_a_la_vez(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    music: FakeMusic,
    library: MusicLibrary,
    tmp_path: Path,
) -> None:
    job_id, _ = seed_video(factory, engine, media, tmp_path)
    song = add_song(library)
    slots = approval_music_service._MIX_SLOTS
    with music.turn:  # el mismo cliente ya está cambiando otra
        code, data = put_music(client, csrf_headers, job_id, {"cancion_id": song.id})
    assert code == 409 and data["error"]["code"] == "musica_ocupada"  # type: ignore[index]
    with slots, slots:  # otros clientes ocupan todos los puestos
        code, data = put_music(client, csrf_headers, job_id, {"cancion_id": song.id})
    assert code == 409 and data["error"]["code"] == "musica_ocupada"  # type: ignore[index]
    assert put_music(client, csrf_headers, job_id, {"cancion_id": song.id})[0] == 200


def test_si_la_mezcla_falla_se_libera_el_turno(
    client: TestClient,
    csrf_headers: dict[str, str],
    factory: sessionmaker[Session],
    engine: AutomationEngine,
    media: FakeMedia,
    music: FakeMusic,
    library: MusicLibrary,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id, _ = seed_video(factory, engine, media, tmp_path)
    song = add_song(library)

    def broken(*args: Any, **kwargs: Any) -> MixResult:
        raise ConflictError("falló la mezcla", code="prueba")

    with monkeypatch.context() as m:
        m.setattr(music, "mix", broken)
        for _ in range(3):  # más veces que puestos: si se perdiera alguno, diría «ocupada»
            code, data = put_music(client, csrf_headers, job_id, {"cancion_id": song.id})
            assert code == 409 and data["error"]["code"] == "prueba"  # type: ignore[index]
    assert put_music(client, csrf_headers, job_id, {"cancion_id": song.id})[0] == 200


def test_la_biblioteca_tiene_cuota_total(
    library: MusicLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_song(library)
    monkeypatch.setattr(library_module, "MAX_TOTAL_BYTES", library.max_bytes)
    with pytest.raises(ConflictError, match="llena"):
        add_song(library, "otra.mp3", MP3 + b"1")


def test_una_cancion_en_uso_no_se_quita(
    library: MusicLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    song = add_song(library)

    def locked(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("en uso")

    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", locked)
        with pytest.raises(ConflictError, match="usando"):
            library.delete(song.id)
    assert library.get(song.id) is not None


def test_solo_una_subida_a_la_vez(library: MusicLibrary) -> None:
    with library._upload_lock, pytest.raises(ConflictError, match="subiendo"):
        add_song(library)
    assert add_song(library).id
