"""Música de fondo: limpieza de canciones subidas y mezcla con la copia adaptada de un video.

Las mismas reglas que el resto del procesador multimedia (F4-04, P-02): FFmpeg y FFprobe con su
SHA-256 verificado, sin shell, solo el protocolo ``file``, demuxers y decodificadores en lista
blanca y un Job Object con tiempo y memoria limitados.

* ``normalize``: la canción subida (MP3 o M4A, detectada por sus bytes, no por la extensión) se
  REEMPAQUETA solo con su pista de audio y sin metadatos (``-c copy``): así se quitan la carátula
  y las etiquetas, y la canción guardada se revisa después con un sondeo estricto (una sola pista,
  de audio, con códec permitido y duración dentro de los límites).
* ``mix``: mezcla la canción con la copia adaptada (el video se copia sin recodificar; solo se
  codifica el audio en AAC). Si la canción es más corta que el video se repite; al final baja el
  volumen en 1,5 s. Con ``keep_original`` se conserva el sonido del video debajo de la música.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

from app.media.errors import MediaRejectedError, MediaToolError
from app.media.inspector import file_url
from app.media.limits import CODEC_WHITELIST, FORMAT_WHITELIST, MB, PROBE_ANALYZE_US, PROBE_SIZE
from app.media.process import MediaTools, ProcessRunner, run_process

AudioFormat = Literal["mp3", "m4a"]

#: Demuxer de FFmpeg y lista blanca de formatos de cada tipo de canción aceptado.
_DEMUXERS: Final[dict[AudioFormat, tuple[str, str]]] = {
    "mp3": ("mp3", "mp3"),
    "m4a": ("mov", FORMAT_WHITELIST),
}
#: Decodificadores de audio permitidos (``mp3float`` es el decodificador de MP3 de FFmpeg).
AUDIO_DECODERS: Final[str] = "aac,mp3float"
#: Para la mezcla: los del video adaptado más los de la canción.
_MIX_FORMATS: Final[str] = FORMAT_WHITELIST + ",mp3"
_MIX_CODECS: Final[str] = CODEC_WHITELIST + ",mp3float"
#: Códec que debe declarar la pista de la canción limpia.
_EXPECTED_CODEC: Final[dict[AudioFormat, str]] = {"mp3": "mp3", "m4a": "aac"}
_FADE_OUT_S: Final[float] = 1.5


@dataclass(frozen=True)
class MusicLimits:
    """Topes de una canción subida."""

    max_bytes: int = 30 * MB
    max_duration_s: float = 15 * 60.0
    min_duration_s: float = 1.0
    probe_timeout_s: float = 30.0
    normalize_timeout_s: float = 120.0
    mix_timeout_cap_s: float = 600.0

    def mix_timeout(self, duration_s: float) -> float:
        return min(2.0 * max(duration_s, 0.0) + 60.0, self.mix_timeout_cap_s)


@dataclass(frozen=True)
class AudioInfo:
    format: AudioFormat
    codec: str
    duration_s: float
    size_bytes: int


def detect_audio_format(head: bytes) -> AudioFormat | None:
    """Tipo de canción por sus primeros bytes: MP3 (etiqueta ID3 o trama MPEG) o M4A."""
    if head.startswith(b"ID3"):
        return "mp3"
    if len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
        return "mp3"
    if head[4:8] == b"ftyp" and head[8:12] != b"qt  ":
        return "m4a"
    return None


def _volume_factor(volume: int) -> str:
    return f"{max(0, min(volume, 100)) / 100:.2f}"


class MusicProcessor:
    """Operaciones de FFmpeg para la música de fondo."""

    def __init__(
        self,
        tools: MediaTools | None = None,
        *,
        runner: ProcessRunner = run_process,
        limits: MusicLimits | None = None,
    ) -> None:
        self._tools = tools
        self._runner = runner
        self.limits = limits or MusicLimits()

    @property
    def tools(self) -> MediaTools:
        if self._tools is None:
            self._tools = MediaTools.locate()
        return self._tools

    # ------------------------------------------------------------------ canción subida
    def normalize(self, source: Path, fmt: AudioFormat, dest: Path) -> AudioInfo:
        """Deja en ``dest`` solo la pista de audio de ``source``, sin metadatos ni carátula."""
        demuxer, formats = _DEMUXERS[fmt]
        args = [
            str(self.tools.executable("ffmpeg")),  # SHA-256 verificado (P-02)
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            formats,
            "-codec_whitelist",
            AUDIO_DECODERS,
            "-f",
            demuxer,
            "-i",
            file_url(source),
            "-map",
            "0:a:0",
            "-c",
            "copy",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-vn",
            "-sn",
            "-dn",
            "-fflags",
            "+bitexact",
            "-f",
            "mp3" if fmt == "mp3" else "ipod",
            "-y",
            file_url(dest),
        ]
        result = self._runner(args, timeout=self.limits.normalize_timeout_s)
        if result.returncode != 0 or not dest.is_file():
            dest.unlink(missing_ok=True)
            raise MediaRejectedError(
                "No se pudo leer la canción: el archivo está dañado o no es un MP3 o M4A válido.",
                code="cancion_invalida",
            )
        return self.probe(dest, fmt)

    def probe(self, path: Path, fmt: AudioFormat) -> AudioInfo:
        """Sondeo estricto de una canción ya limpia: una sola pista, de audio permitido."""
        demuxer, formats = _DEMUXERS[fmt]
        args = [
            str(self.tools.executable("ffprobe")),
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            formats,
            "-codec_whitelist",
            AUDIO_DECODERS,
            "-probesize",
            PROBE_SIZE,
            "-analyzeduration",
            PROBE_ANALYZE_US,
            "-f",
            demuxer,
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            "-i",
            file_url(path),
        ]
        result = self._runner(args, timeout=self.limits.probe_timeout_s)
        if result.returncode != 0:
            raise MediaRejectedError(
                "La canción está dañada o no es un MP3 o M4A válido.", code="cancion_invalida"
            )
        try:
            data: Any = json.loads(result.stdout.decode("utf-8", errors="replace"))
        except ValueError as exc:
            raise MediaToolError("FFprobe devolvió una respuesta ilegible.") from exc
        streams = data.get("streams") if isinstance(data, dict) else None
        if not isinstance(streams, list) or len(streams) != 1 or not isinstance(streams[0], dict):
            raise MediaRejectedError(
                "La canción debe tener una sola pista de audio.", code="cancion_invalida"
            )
        stream = streams[0]
        codec = str(stream.get("codec_name", ""))
        if stream.get("codec_type") != "audio" or codec != _EXPECTED_CODEC[fmt]:
            raise MediaRejectedError(
                "La canción debe ser un MP3 o un M4A (AAC).", code="cancion_invalida"
            )
        fmt_info = data.get("format") if isinstance(data.get("format"), dict) else {}
        duration = _duration(fmt_info, stream)
        lim = self.limits
        if duration is None or duration < lim.min_duration_s:
            raise MediaRejectedError("La canción es demasiado corta.", code="cancion_corta")
        if duration > lim.max_duration_s:
            raise MediaRejectedError(
                f"La canción dura {duration / 60:.1f} min; el máximo es "
                f"{lim.max_duration_s / 60:.0f} min.",
                code="cancion_larga",
            )
        return AudioInfo(fmt, codec, duration, path.stat().st_size)

    # ------------------------------------------------------------------ mezcla
    def mix(
        self,
        video: Path,
        song: Path,
        song_format: AudioFormat,
        out: Path,
        *,
        duration_s: float,
        video_has_audio: bool,
        volume: int,
        keep_original: bool,
        audio_kbps: int = 128,
    ) -> None:
        """Escribe en ``out`` el video con la canción de fondo (el video no se recodifica)."""
        if not math.isfinite(duration_s) or duration_s <= 0:
            raise MediaRejectedError("No se pudo determinar la duración del video.")
        dur = f"{duration_s:.3f}"
        fade_start = f"{max(0.0, duration_s - _FADE_OUT_S):.3f}"
        music = (
            f"[1:a:0]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={_volume_factor(volume)},atrim=duration={dur},"
            f"afade=t=out:st={fade_start}:d={_FADE_OUT_S}"
        )
        if keep_original and video_has_audio:
            graph = (
                f"{music}[m];[0:a:0]aformat=sample_rates=48000:channel_layouts=stereo[o];"
                "[o][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]"
            )
        else:
            graph = f"{music}[a]"
        demuxer, _ = _DEMUXERS[song_format]
        args = [
            str(self.tools.executable("ffmpeg")),
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            _MIX_FORMATS,
            "-codec_whitelist",
            _MIX_CODECS,
            "-f",
            "mov",
            "-i",
            file_url(video),
            "-stream_loop",
            "-1",
            "-f",
            demuxer,
            "-i",
            file_url(song),
            "-filter_complex",
            graph,
            "-map",
            "0:v:0",
            "-map",
            "[a]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            f"{audio_kbps}k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-t",
            dur,
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-sn",
            "-dn",
            "-fflags",
            "+bitexact",
            "-flags:a",
            "+bitexact",
            "-movflags",
            "+faststart",
            "-f",
            "mp4",
            "-y",
            file_url(out),
        ]
        result = self._runner(args, timeout=self.limits.mix_timeout(duration_s))
        if result.returncode != 0 or not out.is_file():
            out.unlink(missing_ok=True)
            raise MediaToolError("FFmpeg no pudo poner la música en el video.")


def _duration(fmt_info: dict[str, Any], stream: dict[str, Any]) -> float | None:
    for raw in (fmt_info.get("duration"), stream.get("duration")):
        try:
            value = float(str(raw))
        except ValueError:
            continue
        if math.isfinite(value):
            return value
    return None
