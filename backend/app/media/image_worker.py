"""Trabajador aislado de imágenes (P-01): TODA la decodificación con Pillow ocurre aquí.

Se ejecuta como script independiente, dentro de un Job Object (1 GB, 1 proceso, tiempo
máximo), con el intérprete BASE de Python::

    python.exe -I -S -B image_worker.py <site-packages> <carpeta de la llamada>

* ``-I`` (aislado: sin PYTHON*, sin sitio de usuario, sin la carpeta del script ni el
  directorio actual en ``sys.path``), ``-S`` (sin ``site``: no se cargan ``.pth`` ni el
  ``site-packages`` global) y ``-B`` (no escribe ``.pyc``).
* Solo importa la biblioteca estándar y Pillow (desde el ``site-packages`` indicado, que se
  añade al FINAL de ``sys.path``). No importa nada del paquete ``app``: no tiene la clave de la
  IA, ni la base de datos, ni la sesión.
* Entrada y salida por archivos de nombre FIJO dentro de la carpeta de la llamada (en el
  directorio de trabajo): ``peticion.json``, ``entrada`` (copia del archivo), ``salida.jpg`` y
  ``respuesta.json``. No acepta rutas en la petición.
* Protocolo JSON mínimo (versión 1), validado en los dos extremos. Los mensajes al usuario los
  redacta el backend a partir del ``code``; el trabajador nunca devuelve texto libre.
"""

from __future__ import annotations

import io
import json
import os
import sys
import warnings
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

if TYPE_CHECKING:  # pragma: no cover
    from PIL import Image as PILImage

PROTOCOL_VERSION: Final[int] = 1
REQUEST_NAME: Final[str] = "peticion.json"
RESPONSE_NAME: Final[str] = "respuesta.json"
INPUT_NAME: Final[str] = "entrada"
OUTPUT_NAME: Final[str] = "salida.jpg"
MAX_REQUEST_BYTES: Final[int] = 64 * 1024
MAX_RESPONSE_BYTES: Final[int] = 16 * 1024
PILLOW_FORMATS: Final[tuple[str, ...]] = ("JPEG", "PNG", "WEBP")
#: Tope absoluto (aunque la petición pida más): 100 Mpx de entrada y de lienzo.
PIXELS_CAP: Final[int] = 100_000_000
SIDE_CAP: Final[int] = 30_000
MAX_ATTEMPTS: Final[int] = 8
MAX_QUALITIES: Final[int] = 10
PAD_STYLES: Final[frozenset[str]] = frozenset({"desenfoque", "color_neutro"})

#: Códigos que puede devolver el trabajador (el backend rechaza cualquier otro).
ERROR_CODES: Final[frozenset[str]] = frozenset(
    {
        "peticion_invalida",
        "demasiados_pixeles",
        "bomba_descompresion",
        "imagen_danada",
        "demasiado_pequena",
        "animada",
        "imagen_cambio",
        "no_comprimible",
        "memoria_agotada",
        "error_interno",
    }
)
#: Operaciones que el trabajador puede declarar (lista blanca).
WORKER_OPS: Final[frozenset[str]] = frozenset(
    {
        "orientacion_exif_aplicada",
        "icc_a_srgb",
        "icc_invalido_ignorado",
        "cmyk_a_rgb",
        "transparencia_sobre_blanco",
    }
)
_BLUR_DOWNSCALE = 8
_EXIT_OK = 0
_EXIT_REJECTED = 2
_EXIT_MEMORY = 3


class _RejectedError(Exception):
    def __init__(self, code: str, **extra: int) -> None:
        super().__init__(code)
        self.code = code
        self.extra = extra


# ------------------------------------------------------------------ validación
def _int(data: dict[str, Any], key: str, low: int, high: int) -> int:
    value = data.get(key)
    if type(value) is not int or not low <= value <= high:
        raise _RejectedError("peticion_invalida")
    return value


def _keys(data: object, allowed: set[str]) -> dict[str, Any]:
    if not isinstance(data, dict) or set(data) != allowed:
        raise _RejectedError("peticion_invalida")
    return data


def _attempt(raw: object) -> dict[str, int]:
    names = {"canvas_w", "canvas_h", "content_w", "content_h", "x", "y"}
    data = _keys(raw, names)
    att = {k: _int(data, k, 0 if k in ("x", "y") else 1, SIDE_CAP) for k in names}
    if (
        att["canvas_w"] * att["canvas_h"] > PIXELS_CAP
        or att["x"] + att["content_w"] > att["canvas_w"]
        or att["y"] + att["content_h"] > att["canvas_h"]
    ):
        raise _RejectedError("peticion_invalida")
    return att


def parse_request(raw: bytes) -> dict[str, Any]:
    """Valida la petición (tipos exactos, rangos, sin claves de más)."""
    if len(raw) > MAX_REQUEST_BYTES:
        raise _RejectedError("peticion_invalida")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise _RejectedError("peticion_invalida") from exc
    if not isinstance(data, dict) or data.get("v") != PROTOCOL_VERSION:
        raise _RejectedError("peticion_invalida")
    op = data.get("op")
    if op == "inspeccionar":
        req = _keys(data, {"v", "op", "max_pixels", "min_side"})
        _int(req, "max_pixels", 1, PIXELS_CAP)
        _int(req, "min_side", 1, SIDE_CAP)
        return req
    if op != "adaptar":
        raise _RejectedError("peticion_invalida")
    req = _keys(
        data,
        {
            "v",
            "op",
            "max_pixels",
            "src_w",
            "src_h",
            "max_bytes",
            "pad",
            "background",
            "qualities",
            "attempts",
        },
    )
    _int(req, "max_pixels", 1, PIXELS_CAP)
    _int(req, "src_w", 1, SIDE_CAP)
    _int(req, "src_h", 1, SIDE_CAP)
    _int(req, "max_bytes", 1, 1 << 40)
    if req["pad"] not in PAD_STYLES:
        raise _RejectedError("peticion_invalida")
    bg, qualities, attempts = req["background"], req["qualities"], req["attempts"]
    if (
        not isinstance(bg, list)
        or len(bg) != 3
        or any(type(c) is not int or not 0 <= c <= 255 for c in bg)
    ):
        raise _RejectedError("peticion_invalida")
    if (
        not isinstance(qualities, list)
        or not 1 <= len(qualities) <= MAX_QUALITIES
        or any(type(q) is not int or not 1 <= q <= 95 for q in qualities)
    ):
        raise _RejectedError("peticion_invalida")
    if not isinstance(attempts, list) or not 1 <= len(attempts) <= MAX_ATTEMPTS:
        raise _RejectedError("peticion_invalida")
    req["attempts"] = [_attempt(a) for a in attempts]
    return req


# --------------------------------------------------------------------- Pillow
def _harden(max_pixels: int) -> None:
    from PIL import Image, ImageFile

    Image.MAX_IMAGE_PIXELS = max_pixels
    ImageFile.LOAD_TRUNCATED_IMAGES = False


def _open(path: Path) -> PILImage.Image:
    from PIL import Image

    return Image.open(path, formats=list(PILLOW_FORMATS))


def _decode_errors() -> tuple[type[BaseException], ...]:
    from PIL import UnidentifiedImageError

    return (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError)


def inspect_image(folder: Path, req: dict[str, Any]) -> dict[str, Any]:
    from PIL import Image

    max_pixels, min_side = req["max_pixels"], req["min_side"]
    _harden(max_pixels)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with _open(folder / INPUT_NAME) as im:
                width, height = im.size
                if width * height > max_pixels:
                    raise _RejectedError("demasiados_pixeles", width=width, height=height)
                if min(width, height) < min_side:
                    raise _RejectedError("demasiado_pequena")
                if getattr(im, "n_frames", 1) > 1 or getattr(im, "is_animated", False):
                    raise _RejectedError("animada")
                fmt = str(im.format or "").lower()
                fmt = "jpeg" if fmt == "mpo" else fmt  # JPEG con varias imágenes (una sola aquí)
                mode = im.mode
                has_icc = bool(im.info.get("icc_profile"))
                has_alpha = "A" in im.getbands() or "transparency" in im.info
                exif = im.getexif()
                has_exif = bool(exif)
                orientation = exif.get(0x0112, 1)
                im.load()  # decodifica todo: detecta archivos truncados/corruptos
    except _RejectedError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise _RejectedError("bomba_descompresion") from exc
    except _decode_errors() as exc:
        raise _RejectedError("imagen_danada") from exc
    if type(orientation) is not int or not 1 <= orientation <= 8:
        orientation = 1
    return {
        "format": fmt,
        "width": width,
        "height": height,
        "mode": mode,
        "has_icc": has_icc,
        "has_alpha": has_alpha,
        "has_exif": has_exif,
        "orientation": orientation,
    }


def _srgb_icc_bytes() -> bytes:
    from PIL import ImageCms

    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def to_srgb(im: PILImage.Image, ops: list[str]) -> PILImage.Image:
    """Convierte a RGB sRGB (perfil ICC convertido) y aplana la transparencia en blanco."""
    from PIL import Image, ImageCms

    icc = im.info.get("icc_profile")
    has_alpha = "A" in im.getbands() or "transparency" in im.info
    if im.mode == "P":
        im = im.convert("RGBA" if has_alpha else "RGB")
    elif im.mode in ("LA", "La", "PA"):
        im = im.convert("RGBA")
    alpha = im.getchannel("A") if im.mode == "RGBA" else None
    base = im
    if im.mode not in ("RGB", "CMYK"):
        base = im.convert("RGB")
    converted = False
    if icc and base.mode in ("RGB", "CMYK"):
        try:
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            transformed = ImageCms.profileToProfile(
                base,
                src,
                ImageCms.createProfile("sRGB"),
                renderingIntent=ImageCms.Intent.PERCEPTUAL,
                outputMode="RGB",
            )
            if transformed is None:
                raise ValueError("conversión ICC sin resultado")
            base = transformed
            converted = True
            ops.append("icc_a_srgb")
        except (ImageCms.PyCMSError, OSError, ValueError):
            ops.append("icc_invalido_ignorado")
    if not converted and base.mode != "RGB":
        base = base.convert("RGB")
        ops.append("cmyk_a_rgb")
    if alpha is not None:
        white = Image.new("RGB", base.size, (255, 255, 255))
        base = Image.composite(base, white, alpha)
        ops.append("transparencia_sobre_blanco")
    return base


def compose(
    rgb: PILImage.Image, att: dict[str, int], pad: str, background: tuple[int, int, int]
) -> PILImage.Image:
    """Pinta el contenido COMPLETO en el lienzo; el resto es relleno."""
    from PIL import Image, ImageFilter, ImageOps

    content = rgb
    if rgb.size != (att["content_w"], att["content_h"]):
        content = rgb.resize((att["content_w"], att["content_h"]), Image.Resampling.LANCZOS)
    size = (att["canvas_w"], att["canvas_h"])
    if size == content.size:
        return content
    if pad == "desenfoque":
        small = (max(8, size[0] // _BLUR_DOWNSCALE), max(8, size[1] // _BLUR_DOWNSCALE))
        # El fondo SI puede recortarse: es solo relleno desenfocado, no contenido.
        bg = ImageOps.fit(rgb, small, Image.Resampling.BOX)
        bg = bg.filter(ImageFilter.GaussianBlur(3)).resize(size, Image.Resampling.BICUBIC)
    else:
        bg = Image.new("RGB", size, background)
    bg.paste(content, (att["x"], att["y"]))
    return bg


def adapt_image(folder: Path, req: dict[str, Any]) -> dict[str, Any]:
    from PIL import Image, ImageOps

    _harden(req["max_pixels"])
    ops: list[str] = []
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with _open(folder / INPUT_NAME) as im:
                im.load()
                oriented: PILImage.Image = ImageOps.exif_transpose(im) or im
                if oriented is not im:
                    ops.append("orientacion_exif_aplicada")
                rgb = to_srgb(oriented, ops)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise _RejectedError("bomba_descompresion") from exc
    except _decode_errors() as exc:
        raise _RejectedError("imagen_danada") from exc
    if rgb.size != (req["src_w"], req["src_h"]):
        raise _RejectedError("imagen_cambio")
    out = folder / OUTPUT_NAME
    icc = _srgb_icc_bytes()
    bg = (req["background"][0], req["background"][1], req["background"][2])
    qualities = sorted(set(req["qualities"]), reverse=True)
    for index, att in enumerate(req["attempts"]):
        canvas = compose(rgb, att, req["pad"], bg)
        for quality in qualities:
            canvas.save(out, "JPEG", quality=quality, optimize=True, icc_profile=icc)
            if out.stat().st_size <= req["max_bytes"]:
                return {"attempt": index, "quality": quality, "ops": ops}
    out.unlink(missing_ok=True)
    raise _RejectedError("no_comprimible")


# ----------------------------------------------------------------- respuesta
def _write_response(folder: Path, payload: dict[str, Any]) -> None:
    data = json.dumps({"v": PROTOCOL_VERSION, **payload}, ensure_ascii=True).encode("ascii")
    tmp = folder / (RESPONSE_NAME + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, folder / RESPONSE_NAME)


def run(folder: Path) -> int:
    """Atiende UNA petición de la carpeta ``folder``. Devuelve el código de salida."""
    try:
        try:
            req = parse_request((folder / REQUEST_NAME).read_bytes()[: MAX_REQUEST_BYTES + 1])
        except OSError as exc:
            raise _RejectedError("peticion_invalida") from exc
        if req["op"] == "inspeccionar":
            result = {"ok": True, "info": inspect_image(folder, req)}
        else:
            result = {"ok": True, **adapt_image(folder, req)}
    except _RejectedError as exc:
        _write_response(folder, {"ok": False, "code": exc.code, **exc.extra})
        return _EXIT_REJECTED
    except MemoryError:
        (folder / OUTPUT_NAME).unlink(missing_ok=True)
        _write_response(folder, {"ok": False, "code": "memoria_agotada"})
        return _EXIT_MEMORY
    _write_response(folder, result)
    return _EXIT_OK


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        return _EXIT_REJECTED
    site_dir, folder = Path(argv[1]), Path(argv[2])
    if not site_dir.is_absolute() or not folder.is_absolute() or not folder.is_dir():
        return _EXIT_REJECTED
    if str(site_dir) not in sys.path:
        sys.path.append(str(site_dir))  # al final: la biblioteca estándar no se puede suplantar
    try:
        return run(folder)
    except MemoryError:
        return _EXIT_MEMORY


if __name__ == "__main__":  # pragma: no cover - se ejecuta en el subproceso
    sys.exit(main(sys.argv))
