"""MediaAdapter con imágenes: perfiles, relleno sin recorte, color, metadatos (F4-05, F4-06)."""

from __future__ import annotations

import hashlib
import io
import os
import time
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageCms

from app.media import (
    PROFILES,
    AdaptStatus,
    MediaAdapter,
    MediaKind,
    PadStyle,
    PlatformProfile,
    WorkDir,
    get_profile,
)
from tests.media.helpers import assert_content_intact, close_to, make_marked_image, save_image
from tests.media.test_inspector import png_declaring

IMAGE_PROFILES = [k for k, p in PROFILES.items() if p.kind is MediaKind.IMAGE]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assert_aspect_ok(prof: PlatformProfile, width: int, height: int) -> None:
    ratio = width / height
    assert prof.min_aspect - 0.002 <= ratio <= prof.max_aspect + 0.002, ratio


# ------------------------------------------------------------------ perfiles
def test_perfiles_son_datos_coherentes() -> None:
    assert set(PROFILES) == {
        "instagram_feed_image",
        "instagram_reel",
        "facebook_photo",
        "facebook_video",
        "tiktok_video",
        "whatsapp_status_image",
        "whatsapp_status_video",
    }
    for key, prof in PROFILES.items():
        assert prof.key == key
        assert prof.min_aspect <= prof.max_aspect
        assert prof.max_bytes > 0
    ig = get_profile("instagram_feed_image")
    assert (ig.max_bytes, ig.min_aspect, ig.max_aspect) == (8 * 2**20, 0.8, 1.91)
    assert not ig.unconfirmed
    wa = get_profile("whatsapp_status_video")
    assert wa.is_exact_aspect
    assert {"tamano_maximo", "duracion_maxima"} <= wa.unconfirmed
    assert get_profile("tiktok_video").platform == "tiktok"
    with pytest.raises(KeyError, match="desconocido"):
        get_profile("myspace")


# ---------------------------------------------------------------- generales
@pytest.mark.parametrize("key", IMAGE_PROFILES)
def test_cada_perfil_de_imagen(src_dir: Path, adapter: MediaAdapter, key: str) -> None:
    prof = get_profile(key)
    source = save_image(src_dir / "a.jpg", make_marked_image((1200, 900)), "JPEG")
    result = adapter.adapt(source, key)
    assert result.status is AdaptStatus.ADAPTED and result.ok
    assert result.output_path is not None and result.output_path.suffix == ".jpg"
    assert result.mime_type == "image/jpeg"
    assert result.unconfirmed_limits == tuple(sorted(prof.unconfirmed))
    with Image.open(result.output_path) as out:
        assert (out.format, out.mode) == ("JPEG", "RGB")
        assert out.size == (result.width, result.height)
    assert result.size_bytes is not None and result.size_bytes <= prof.max_bytes
    assert result.width is not None and result.height is not None
    assert_aspect_ok(prof, result.width, result.height)
    if prof.max_width:
        assert result.width <= prof.max_width
    assert result.sha256 == sha(result.output_path)
    assert result.content_box is not None
    assert_content_intact(source, result.output_path, result.content_box)


def test_instagram_4_a_3_dentro_de_rango_sin_relleno_y_reducida(
    src_dir: Path, adapter: MediaAdapter
) -> None:
    source = save_image(src_dir / "a.jpg", make_marked_image((4000, 3000)))
    result = adapter.adapt(source, "instagram_feed_image")
    assert (result.width, result.height) == (1440, 1080)
    assert result.padded is False
    assert result.content_box == (0, 0, 1440, 1080)


def test_imagen_cuadrada_instagram_no_se_toca_la_proporcion(
    src_dir: Path, adapter: MediaAdapter
) -> None:
    source = save_image(src_dir / "a.jpg", make_marked_image((1000, 1000)))
    result = adapter.adapt(source, "instagram_feed_image")
    assert (result.width, result.height, result.padded) == (1000, 1000, False)


def test_imagen_pequena_se_amplia_hasta_el_minimo_y_muy_pequena_no_es_adaptable(
    src_dir: Path, adapter: MediaAdapter
) -> None:
    small = save_image(src_dir / "s.jpg", make_marked_image((200, 200)))
    assert adapter.adapt(small, "instagram_feed_image").width == 320
    tiny = save_image(src_dir / "t.jpg", make_marked_image((100, 100)))
    result = adapter.adapt(tiny, "instagram_feed_image")
    assert not result.ok
    assert result.reason_code == "demasiado_pequeno"
    assert "Instagram" in (result.reason or "")


# ------------------------------------------------- proporciones: SOLO relleno
EXTREMES = [(3000, 300), (300, 3000), (4000, 1000), (1000, 4000), (2000, 1000), (700, 1000)]


@pytest.mark.parametrize("style", list(PadStyle))
@pytest.mark.parametrize("key", ["instagram_feed_image", "whatsapp_status_image", "facebook_photo"])
@pytest.mark.parametrize(("w", "h"), EXTREMES)
def test_proporciones_extremas_rellenan_y_nunca_recortan(
    src_dir: Path, workdir: WorkDir, w: int, h: int, key: str, style: PadStyle
) -> None:
    prof = get_profile(key)
    source = save_image(src_dir / "e.jpg", make_marked_image((w, h)), "JPEG", quality=95)
    result = MediaAdapter(workdir, pad_style=style).adapt(source, key)
    assert result.ok, result.reason
    assert result.output_path is not None and result.content_box is not None
    assert result.width is not None and result.height is not None
    assert_aspect_ok(prof, result.width, result.height)
    x0, y0, x1, y1 = result.content_box
    assert 0 <= x0 < x1 <= result.width and 0 <= y0 < y1 <= result.height
    # Sin deformar: la caja conserva la proporción original (error < 2 %).
    assert abs((x1 - x0) / (y1 - y0) - w / h) / (w / h) < 0.02
    # Todo el contenido original (los 4 marcos de color) está dentro de la caja.
    assert_content_intact(source, result.output_path, result.content_box)
    if result.padded and style is PadStyle.SOLID:
        with Image.open(result.output_path) as out:
            assert close_to(out.convert("RGB").getpixel((0, 0)), (240, 240, 240), 12)
    assert ("relleno_" + style.value in result.operations) is result.padded


def test_whatsapp_exige_9_16_exacto(src_dir: Path, adapter: MediaAdapter) -> None:
    source = save_image(src_dir / "a.jpg", make_marked_image((1000, 1000)))
    result = adapter.adapt(source, "whatsapp_status_image")
    assert result.ok
    assert result.width is not None and result.height is not None
    assert result.width * 16 == result.height * 9  # 9:16 exacto, sin ampliar de más
    assert result.padded


# ------------------------------------------------------------------- color
def test_cmyk_se_convierte_a_srgb(src_dir: Path, adapter: MediaAdapter) -> None:
    source = src_dir / "cmyk.jpg"
    Image.new("CMYK", (400, 300), (0, 255, 255, 0)).save(source, "JPEG")
    with Image.open(source) as probe:
        assert probe.mode == "CMYK"
    result = adapter.adapt(source, "instagram_feed_image")
    assert result.ok and result.output_path is not None
    assert "cmyk_a_rgb" in result.operations
    with Image.open(result.output_path) as out:
        assert out.mode == "RGB"
        r, g, b = out.getpixel((200, 150))
        assert r > 200 and g < 90 and b < 90


def test_perfil_icc_se_convierte_a_srgb_y_se_conserva_solo_srgb(
    src_dir: Path, adapter: MediaAdapter
) -> None:
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    source = save_image(
        src_dir / "icc.jpg", make_marked_image((400, 300)), "JPEG", icc_profile=srgb
    )
    result = adapter.adapt(source, "instagram_feed_image")
    assert result.ok and result.output_path is not None
    assert "icc_a_srgb" in result.operations
    with Image.open(result.output_path) as out:
        icc = out.info.get("icc_profile")
        assert icc is not None
        desc = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc)))
        assert "sRGB" in desc


def test_png_con_alfa_se_aplana_sobre_blanco(src_dir: Path, adapter: MediaAdapter) -> None:
    im = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (200, 400), (0, 160, 0, 255)), (200, 0))
    source = save_image(src_dir / "alfa.png", im, "PNG")
    result = adapter.adapt(source, "instagram_feed_image")
    assert result.ok and result.output_path is not None
    assert "transparencia_sobre_blanco" in result.operations
    with Image.open(result.output_path) as out:
        assert out.mode == "RGB"
        rgb = out.convert("RGB")
        assert min(rgb.getpixel((50, 200))) > 245  # antes transparente
        assert close_to(rgb.getpixel((350, 200)), (0, 160, 0), 30)


def test_png_con_paleta_y_transparencia(src_dir: Path, adapter: MediaAdapter) -> None:
    im = Image.new("P", (300, 300), 0)
    im.putpalette([255, 0, 0, 0, 0, 255] + [0] * 250 * 3)
    im.paste(1, (150, 0, 300, 300))
    source = src_dir / "pal.png"
    im.save(source, "PNG", transparency=0)
    result = adapter.adapt(source, "instagram_feed_image")
    assert result.ok and result.output_path is not None
    with Image.open(result.output_path) as out:
        rgb = out.convert("RGB")
        assert min(rgb.getpixel((20, 150))) > 245
        assert close_to(rgb.getpixel((250, 150)), (0, 0, 255), 40)


def test_webp_de_entrada(src_dir: Path, adapter: MediaAdapter) -> None:
    source = save_image(src_dir / "a.webp", make_marked_image((500, 400)), "WEBP")
    result = adapter.adapt(source, "facebook_photo")
    assert result.ok and result.output_path is not None
    assert result.output_path.suffix == ".jpg"


# ---------------------------------------------------------------- metadatos
def exif_con_gps(orientation: int = 1) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "TestCamera"
    exif[0x0110] = "Modelo-X-12345"
    exif[0x013B] = "Autor Secreto"
    exif[0x0112] = orientation
    exif[0x8825] = {1: "N", 2: (4.0, 36.0, 0.0), 3: "W", 4: (74.0, 5.0, 0.0)}
    return exif.tobytes()


def test_F4_05_exif_y_gps_se_eliminan_de_la_copia(src_dir: Path, adapter: MediaAdapter) -> None:
    source = save_image(
        src_dir / "gps.jpg", make_marked_image((600, 600)), "JPEG", exif=exif_con_gps()
    )
    with Image.open(source) as probe:  # precondición: la entrada SI trae PII
        exif = probe.getexif()
        assert exif.get(0x010F) == "TestCamera"
        assert exif.get_ifd(0x8825)
    result = adapter.adapt(source, "instagram_feed_image")
    assert result.ok and result.output_path is not None
    assert "sin_metadatos" in result.operations
    raw = result.output_path.read_bytes()
    for needle in (b"TestCamera", b"Modelo-X", b"Secreto", b"Exif\x00", b"ns.adobe.com"):
        assert needle not in raw
    with Image.open(result.output_path) as out:
        assert len(out.getexif()) == 0
        assert not out.getexif().get_ifd(0x8825)
        assert "exif" not in out.info


def test_F4_05_la_orientacion_exif_se_aplica_antes_de_borrarla(
    src_dir: Path, adapter: MediaAdapter
) -> None:
    source = save_image(
        src_dir / "giro.jpg", make_marked_image((600, 600)), "JPEG", exif=exif_con_gps(3)
    )
    result = adapter.adapt(source, "instagram_feed_image")
    assert result.ok and result.output_path is not None
    assert "orientacion_exif_aplicada" in result.operations
    with Image.open(result.output_path) as out:
        rgb = out.convert("RGB")
        assert close_to(rgb.getpixel((300, 2)), (0, 0, 255))  # el borde azul quedó arriba


# ----------------------------------------------------------- tamaño / calidad
def noise_jpeg(path: Path, side: int = 1200) -> Path:
    im = Image.frombytes("RGB", (side, side), os.urandom(side * side * 3))
    return save_image(path, im, "JPEG", quality=95)


def test_compresion_hasta_cumplir_el_tamano(
    src_dir: Path, workdir: WorkDir, adapter: MediaAdapter
) -> None:
    source = noise_jpeg(src_dir / "ruido.jpg")
    cap = 700_000
    prof = replace(get_profile("instagram_feed_image"), max_bytes=cap)
    result = adapter.adapt(source, prof)
    assert result.ok, result.reason
    assert result.size_bytes is not None and result.size_bytes <= cap
    assert result.output_path is not None and result.output_path.stat().st_size <= cap
    assert len(list(workdir.root.iterdir())) == 1


def test_no_adaptable_si_no_cabe_sin_perder_calidad_minima(
    src_dir: Path, workdir: WorkDir, adapter: MediaAdapter
) -> None:
    source = noise_jpeg(src_dir / "ruido.jpg")
    prof = replace(get_profile("instagram_feed_image"), max_bytes=3000)
    result = adapter.adapt(source, prof)
    assert result.status is AdaptStatus.NOT_ADAPTABLE
    assert result.reason_code == "no_comprimible"
    assert result.output_path is None
    assert "calidad mínima" in (result.reason or "")
    assert list(workdir.root.iterdir()) == []  # no quedan parciales


# ------------------------------------------------- rechazos y originales
def test_tipo_incompatible_imagen_con_perfil_de_video(src_dir: Path, adapter: MediaAdapter) -> None:
    source = save_image(src_dir / "a.jpg", make_marked_image((400, 400)))
    result = adapter.adapt(source, "instagram_reel")
    assert not result.ok and result.reason_code == "tipo_incompatible"


def test_F4_03_bomba_de_descompresion_no_tumba_y_omite(
    src_dir: Path, adapter: MediaAdapter
) -> None:
    source = src_dir / "bomba.png"
    source.write_bytes(png_declaring(40000, 40000))
    start = time.monotonic()
    result = adapter.adapt(source, "instagram_feed_image")
    assert time.monotonic() - start < 2
    assert result.status is AdaptStatus.NOT_ADAPTABLE
    assert result.reason_code in {"bomba_descompresion", "demasiados_pixeles"}


def test_extension_falsa_ejecutable_no_es_adaptable(src_dir: Path, adapter: MediaAdapter) -> None:
    source = src_dir / "virus.jpg"
    source.write_bytes(b"MZ" + b"\x00" * 200)
    result = adapter.adapt(source, "instagram_feed_image")
    assert not result.ok
    assert result.reason_code == "formato_no_permitido"
    assert "ejecutable de Windows" in (result.reason or "")


def test_F4_06_error_inesperado_no_tumba_el_backend(
    src_dir: Path, adapter: MediaAdapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = save_image(src_dir / "a.jpg", make_marked_image((400, 400)))

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("falla interna con datos privados C:\\secreto")

    from app.media.imaging import ImageSandbox

    monkeypatch.setattr(ImageSandbox, "adapt", boom)
    result = adapter.adapt(source, "instagram_feed_image")
    assert not result.ok and result.reason_code == "error_inesperado"
    assert "secreto" not in (result.reason or "")


def test_el_original_nunca_se_modifica(src_dir: Path, adapter: MediaAdapter) -> None:
    source = save_image(
        src_dir / "orig.jpg", make_marked_image((3000, 300)), "JPEG", exif=exif_con_gps()
    )
    before = (sha(source), source.stat().st_mtime_ns, source.stat().st_size)
    names_before = sorted(p.name for p in src_dir.iterdir())
    for key in IMAGE_PROFILES:
        result = adapter.adapt(source, key)
        assert result.ok
        assert result.source_sha256 == before[0]
    assert (sha(source), source.stat().st_mtime_ns, source.stat().st_size) == before
    assert sorted(p.name for p in src_dir.iterdir()) == names_before
    assert result.output_path is not None and result.output_path != source


def test_B05_ruta_fuera_de_las_raices_no_se_lee_para_el_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.media import AdaptStatus, MediaAdapter, WorkDir
    from app.media import adapter as adapter_module

    fuera = tmp_path / "fuera.jpg"
    fuera.write_bytes(b"x" * 10)
    leidos: list[Path] = []
    monkeypatch.setattr(adapter_module, "sha256_file", lambda p: leidos.append(p) or "h")
    permitida = tmp_path / "permitida"
    permitida.mkdir()
    with WorkDir.session(tmp_path / "trabajo") as wd:
        adaptador = MediaAdapter(wd, allowed_input_roots=[permitida])
        result = adaptador.adapt(fuera, "instagram_feed_image")
    assert result.status is AdaptStatus.NOT_ADAPTABLE
    assert leidos == []
