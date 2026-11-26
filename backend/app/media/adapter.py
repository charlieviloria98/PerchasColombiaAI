"""MediaAdapter: produce COPIAS adaptadas por plataforma (el original nunca se toca)."""

from __future__ import annotations

import contextlib
import io
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from PIL import Image, ImageCms, ImageFilter, ImageOps

from app.media.errors import (
    MediaError,
    MediaRejectedError,
    MediaTimeoutError,
    MediaToolError,
    NotAdaptableError,
)
from app.media.inspector import MediaInfo, MediaInspector, configure_pillow
from app.media.layout import Layout, plan_layout
from app.media.limits import CODEC_WHITELIST, FORMAT_WHITELIST, PILLOW_FORMATS, MediaLimits
from app.media.process import MediaTools, ProcessRunner, run_process, sha256_file
from app.media.profiles import MediaKind, PlatformProfile, get_profile
from app.media.results import AdaptationResult, AdaptStatus, PadStyle
from app.media.workdir import WorkDir, sanitize_display_name

_IMAGE_SHRINKS = (1.0, 0.85, 0.7, 0.55)
_VIDEO_SHRINKS = (1.0, 0.75, 0.5)
_CRF_MAXRATE_KBPS = 10_000
_MIN_VIDEO_KBPS = 100
_MIN_AUDIO_KBPS = 48
_SIZE_MARGIN = 0.88
_BLUR_DOWNSCALE = 8


@dataclass
class _Produced:
    path: Path
    layout: Layout
    ops: list[str]


@cache
def _srgb_icc_bytes() -> bytes:
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


class MediaAdapter:
    """Adapta imágenes y videos a un ``PlatformProfile`` dentro de un ``WorkDir``.

    Garantías: nunca modifica el original; las salidas son copias con nombre UUID dentro
    del directorio de trabajo; sin metadatos EXIF/GPS; el ajuste de proporción es solo por
    relleno (nunca recorte). Si no se puede cumplir el perfil sin perder contenido
    esencial devuelve un resultado ``NOT_ADAPTABLE`` con el motivo (no lanza excepciones
    por problemas del contenido).
    """

    def __init__(
        self,
        workdir: WorkDir,
        *,
        tools: MediaTools | None = None,
        limits: MediaLimits | None = None,
        runner: ProcessRunner = run_process,
        pad_style: PadStyle = PadStyle.BLUR,
        background: tuple[int, int, int] = (240, 240, 240),
        min_quality: int = 70,
        allowed_input_roots: Sequence[Path] = (),
    ) -> None:
        self.workdir = workdir
        self.limits = limits or MediaLimits()
        self._runner = runner
        self.pad_style = pad_style
        self.background = background
        self.min_quality = min_quality
        self.inspector = MediaInspector(
            tools, limits=self.limits, runner=runner, allowed_roots=allowed_input_roots
        )
        configure_pillow(self.limits)

    @property
    def tools(self) -> MediaTools:
        return self.inspector.tools

    # ------------------------------------------------------------------ API
    def adapt(
        self,
        source: Path,
        profile: PlatformProfile | str,
        *,
        original_name: str | None = None,
    ) -> AdaptationResult:
        """Adapta ``source`` al perfil. Nunca lanza por problemas de contenido."""
        prof = get_profile(profile) if isinstance(profile, str) else profile
        name = sanitize_display_name(original_name) if original_name else None
        produced: Path | None = None
        src_hash: str | None = None
        try:
            self.inspector.check_path(source)  # antes de leerlo entero para el hash (B-05)
            src_hash = sha256_file(source)
            info = self.inspector.inspect(source)
            if info.kind is not prof.kind:
                raise NotAdaptableError(
                    f"El archivo es {info.kind.value} y el perfil pide {prof.kind.value}.",
                    code="tipo_incompatible",
                )
            self.workdir.check_capacity(self.limits)
            produced = self.workdir.new_path("jpg" if info.kind is MediaKind.IMAGE else "mp4")
            made = (
                self._adapt_image(info, prof, produced)
                if info.kind is MediaKind.IMAGE
                else self._adapt_video(info, prof, produced)
            )
            if sha256_file(source) != src_hash:
                raise MediaRejectedError(
                    "El archivo original cambió mientras se procesaba.", code="original_cambio"
                )
            out = self.inspector.inspect(made.path)
            if out.size_bytes > prof.max_bytes:
                raise NotAdaptableError(
                    "La copia supera el tamaño permitido.", code="demasiado_grande"
                )
            return AdaptationResult(
                status=AdaptStatus.ADAPTED,
                profile_key=prof.key,
                output_path=made.path,
                sha256=sha256_file(made.path),
                size_bytes=out.size_bytes,
                width=out.width,
                height=out.height,
                duration_s=out.duration_s,
                mime_type="image/jpeg" if out.kind is MediaKind.IMAGE else "video/mp4",
                content_box=made.layout.content_box,
                padded=made.layout.padded,
                operations=tuple(made.ops),
                source_sha256=src_hash,
                source_name=name,
                unconfirmed_limits=tuple(sorted(prof.unconfirmed)),
            )
        except MediaError as exc:
            self._discard(produced)
            return self._fail(prof, src_hash, name, str(exc), exc.code)
        except Exception:
            self._discard(produced)
            return self._fail(
                prof,
                src_hash,
                name,
                "Ocurrió un error inesperado al procesar el archivo; se omite esta red.",
                "error_inesperado",
            )

    # ------------------------------------------------------------- internals
    def _discard(self, path: Path | None) -> None:
        if path is not None:
            with contextlib.suppress(OSError, MediaError):
                self.workdir.discard(path)

    @staticmethod
    def _fail(
        prof: PlatformProfile, src_hash: str | None, name: str | None, reason: str, code: str
    ) -> AdaptationResult:
        return AdaptationResult(
            status=AdaptStatus.NOT_ADAPTABLE,
            profile_key=prof.key,
            reason=f"{prof.label}: {reason}",
            reason_code=code,
            source_sha256=src_hash,
            source_name=name,
            unconfirmed_limits=tuple(sorted(prof.unconfirmed)),
        )

    # ---------------------------------------------------------------- imagen
    @staticmethod
    def _to_srgb(im: Image.Image, ops: list[str]) -> Image.Image:
        """Convierte a RGB sRGB (perfil ICC convertido) y aplana la transparencia en blanco."""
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

    def _compose(self, rgb: Image.Image, layout: Layout) -> Image.Image:
        """Pinta el contenido COMPLETO en el lienzo; el resto es relleno."""
        content = rgb
        if rgb.size != (layout.content_w, layout.content_h):
            content = rgb.resize((layout.content_w, layout.content_h), Image.Resampling.LANCZOS)
        if not layout.padded:
            return content
        size = (layout.canvas_w, layout.canvas_h)
        if self.pad_style is PadStyle.BLUR:
            small = (max(8, size[0] // _BLUR_DOWNSCALE), max(8, size[1] // _BLUR_DOWNSCALE))
            # El fondo SI puede recortarse: es solo relleno desenfocado, no contenido.
            bg = ImageOps.fit(rgb, small, Image.Resampling.BOX)
            bg = bg.filter(ImageFilter.GaussianBlur(3)).resize(size, Image.Resampling.BICUBIC)
        else:
            bg = Image.new("RGB", size, self.background)
        bg.paste(content, (layout.x, layout.y))
        return bg

    def _adapt_image(self, info: MediaInfo, prof: PlatformProfile, out_path: Path) -> _Produced:
        ops: list[str] = []
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(info.path, formats=list(PILLOW_FORMATS)) as im:
                im.load()
                oriented: Image.Image = ImageOps.exif_transpose(im) or im
                if oriented is not im:
                    ops.append("orientacion_exif_aplicada")
                rgb = self._to_srgb(oriented, ops)
        ops += ["jpeg_srgb", "sin_metadatos"]
        qualities = sorted({q for q in (90, 85, 80, 75, self.min_quality) if q >= self.min_quality})
        for shrink in _IMAGE_SHRINKS:
            try:
                layout = plan_layout(rgb.width, rgb.height, prof, shrink=shrink)
            except NotAdaptableError:
                if shrink == 1.0:
                    raise
                break
            canvas = self._compose(rgb, layout)
            for quality in reversed(qualities):
                canvas.save(
                    out_path, "JPEG", quality=quality, optimize=True, icc_profile=_srgb_icc_bytes()
                )
                if out_path.stat().st_size <= prof.max_bytes:
                    if layout.padded:
                        ops.append("relleno_" + self.pad_style.value)
                    if shrink < 1.0:
                        ops.append("reducida_para_cumplir_tamano")
                    if quality < qualities[-1]:
                        ops.append(f"calidad_{quality}")
                    return _Produced(out_path, layout, ops)
        raise NotAdaptableError(
            f"No se pudo dejar la imagen en {prof.max_bytes / 2**20:.0f} MB sin bajar de la "
            "calidad mínima aceptable.",
            code="no_comprimible",
        )

    # ----------------------------------------------------------------- video
    @staticmethod
    def _fps_filter(info: MediaInfo, prof: PlatformProfile) -> str | None:
        fps = info.fps
        if fps is None:
            return None
        if prof.max_fps and fps > prof.max_fps + 0.5:
            return f"fps={prof.max_fps:g}"
        if prof.min_fps and fps < prof.min_fps - 0.5:
            return f"fps={min(30.0, prof.max_fps or 30.0):g}"
        return None

    def _can_remux(self, info: MediaInfo, prof: PlatformProfile, lay: Layout) -> bool:
        """True si basta reempaquetar (sin recodificar) para cumplir el perfil."""
        fps_ok = self._fps_filter(info, prof) is None
        kbps_ok = (
            prof.max_video_kbps is None
            or info.video_kbps is None
            or info.video_kbps <= prof.max_video_kbps
        )
        audio_ok = info.audio_codec in (None, "aac") and (info.audio_sample_rate or 0) <= 48000
        return (
            info.video_codec == "h264"
            and info.pix_fmt == "yuv420p"
            and info.rotation == 0
            and audio_ok
            and fps_ok
            and kbps_ok
            and not lay.padded
            and (lay.canvas_w, lay.canvas_h) == (info.width, info.height)
            and info.size_bytes <= prof.max_bytes
        )

    def _graph(self, info: MediaInfo, prof: PlatformProfile, lay: Layout) -> str:
        tail = [f for f in (self._fps_filter(info, prof), "format=yuv420p") if f]
        scale = f"scale={lay.content_w}:{lay.content_h}:flags=lanczos,setsar=1"
        if not lay.padded:
            return f"[0:v:0]{scale},{','.join(tail)}[v]"
        if self.pad_style is PadStyle.SOLID:
            r, g, b = self.background
            pad = f"pad={lay.canvas_w}:{lay.canvas_h}:{lay.x}:{lay.y}:color=0x{r:02X}{g:02X}{b:02X}"
            return f"[0:v:0]{scale},{pad},{','.join(tail)}[v]"
        radius = max(2, min(lay.canvas_w, lay.canvas_h) // 30)
        bg = (
            f"[a]scale={lay.canvas_w}:{lay.canvas_h}:force_original_aspect_ratio=increase,"
            f"crop={lay.canvas_w}:{lay.canvas_h},setsar=1,boxblur={radius}:2[bg]"
        )
        return (
            f"[0:v:0]split=2[a][b];{bg};[b]{scale}[fg];"
            f"[bg][fg]overlay={lay.x}:{lay.y},{','.join(tail)}[v]"
        )

    def _ffmpeg(self, src: Path, out: Path, middle: list[str], duration: float) -> None:
        args = [
            str(self.tools.ffmpeg),
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            FORMAT_WHITELIST,
            "-codec_whitelist",
            CODEC_WHITELIST,
            "-f",
            "mov",
            "-i",
            str(src),
            *middle,
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-sn",
            "-dn",
            "-fflags",
            "+bitexact",
            "-flags:v",
            "+bitexact",
            "-flags:a",
            "+bitexact",
            "-movflags",
            "+faststart",
            "-use_editlist",
            "0",
            "-f",
            "mp4",
            "-y",
            str(out),
        ]
        result = self._runner(args, timeout=self.limits.ffmpeg_timeout(duration))
        if result.returncode != 0 or not out.is_file():
            raise MediaToolError("FFmpeg no pudo convertir el video.")

    @staticmethod
    def _budget(prof: PlatformProfile, duration: float, has_audio: bool) -> tuple[float, int]:
        """Reparte el presupuesto de bits en (kbps de video, kbps de audio)."""
        total = prof.max_bytes * 8 * _SIZE_MARGIN / max(duration, 1.0) / 1000.0
        if not has_audio:
            return total, prof.audio_kbps
        audio = int(min(prof.audio_kbps, max(_MIN_AUDIO_KBPS, total * 0.2)))
        return total - audio, audio

    def _adapt_video(self, info: MediaInfo, prof: PlatformProfile, out: Path) -> _Produced:
        dur = info.duration_s or 0.0
        if prof.max_duration_s is not None and dur > prof.max_duration_s:
            raise NotAdaptableError(
                f"El video dura {dur:.0f} s y el máximo es {prof.max_duration_s:.0f} s; no se "
                "recorta para no perder contenido.",
                code="demasiado_largo",
            )
        if dur < prof.min_duration_s:
            raise NotAdaptableError(
                f"El video dura {dur:.1f} s y el mínimo es {prof.min_duration_s:.0f} s.",
                code="demasiado_corto",
            )
        base_ops = ["sin_metadatos", "faststart"]
        lay = plan_layout(info.width, info.height, prof, even=True)
        if self._can_remux(info, prof, lay):
            try:
                self._ffmpeg(info.path, out, ["-map", "0:v:0", "-map", "0:a:0?", "-c", "copy"], dur)
                if out.stat().st_size <= prof.max_bytes:
                    return _Produced(out, lay, [*base_ops, "reempaquetado_sin_recodificar"])
            except MediaTimeoutError:
                raise
            except MediaToolError:
                out.unlink(missing_ok=True)  # se intenta recodificar
        attempts: list[tuple[float, float | None]] = [(1.0, None)]
        target, audio_kbps = self._budget(prof, dur, info.has_audio)
        if target >= _MIN_VIDEO_KBPS:
            attempts += [(s, target) for s in _VIDEO_SHRINKS]
        cap = min(prof.max_video_kbps or _CRF_MAXRATE_KBPS, _CRF_MAXRATE_KBPS)
        for shrink, kbps in attempts:
            audio_rate = prof.audio_kbps if kbps is None else audio_kbps
            try:
                lay = plan_layout(info.width, info.height, prof, even=True, shrink=shrink)
            except NotAdaptableError:
                break
            if kbps is None:
                rate = ["-crf", "23", "-maxrate", f"{cap}k", "-bufsize", f"{2 * cap}k"]
            else:
                rate = [
                    "-b:v",
                    f"{kbps:.0f}k",
                    "-maxrate",
                    f"{kbps * 1.2:.0f}k",
                    "-bufsize",
                    f"{kbps * 2:.0f}k",
                ]
            middle = [
                "-filter_complex",
                self._graph(info, prof, lay),
                "-map",
                "[v]",
                "-map",
                "0:a:0?",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-profile:v",
                "high",
                "-pix_fmt",
                "yuv420p",
                *rate,
                "-c:a",
                "aac",
                "-b:a",
                f"{audio_rate}k",
                "-ar",
                "48000",
                "-ac",
                "2",
            ]
            self._ffmpeg(info.path, out, middle, dur)
            if out.stat().st_size <= prof.max_bytes:
                ops = [*base_ops, "h264_aac_mp4"]
                if lay.padded:
                    ops.append("relleno_" + self.pad_style.value)
                if kbps is not None:
                    ops.append("compresion_por_tamano")
                if shrink < 1.0:
                    ops.append("reducido_para_cumplir_tamano")
                if self._fps_filter(info, prof):
                    ops.append("fps_ajustados")
                return _Produced(out, lay, ops)
            out.unlink(missing_ok=True)
        raise NotAdaptableError(
            f"No se pudo dejar el video en {prof.max_bytes / 2**20:.0f} MB con la calidad "
            "mínima aceptable (sin recortarlo ni acortarlo).",
            code="no_comprimible",
        )
