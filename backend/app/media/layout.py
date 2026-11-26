"""Geometría de adaptación: SOLO relleno (letterbox), nunca recorte ni deformación.

El lienzo de salida se obtiene AMPLIANDO el contenido hasta una proporción válida; el
contenido original siempre queda completo dentro del lienzo (``content_box``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from app.media.errors import NotAdaptableError
from app.media.profiles import PlatformProfile

#: Máximo aumento de escala permitido para llegar a un mínimo del perfil.
MAX_UPSCALE = 2.0


@dataclass(frozen=True)
class Layout:
    """Lienzo de salida y posición del contenido original dentro de él."""

    canvas_w: int
    canvas_h: int
    content_w: int
    content_h: int
    x: int
    y: int

    @property
    def padded(self) -> bool:
        return (self.canvas_w, self.canvas_h) != (self.content_w, self.content_h)

    @property
    def content_box(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.x + self.content_w, self.y + self.content_h)


def _round_to(value: float, step: int) -> int:
    return max(step, round(value / step) * step)


def _ceil_to(value: int, step: int) -> int:
    return -(-value // step) * step


def plan_layout(
    src_w: int,
    src_h: int,
    profile: PlatformProfile,
    *,
    even: bool = False,
    shrink: float = 1.0,
) -> Layout:
    """Calcula el lienzo para ``profile`` sin recortar ni deformar.

    ``shrink`` (<= 1) reduce toda la salida para comprimir; si ya no se pueden cumplir
    los mínimos del perfil lanza ``NotAdaptableError``.
    """
    if src_w <= 0 or src_h <= 0:
        raise NotAdaptableError("Dimensiones inválidas.")
    step = 2 if even else 1
    aspect = src_w / src_h
    exact = profile.is_exact_aspect
    if exact:
        frac = Fraction(profile.min_aspect).limit_denominator(100)
        p, q = frac.numerator, frac.denominator
        k = max(math.ceil(src_w / p), math.ceil(src_h / q))
        cw, ch = p * k, q * k
    else:
        cw, ch = src_w, src_h
        if aspect < profile.min_aspect:
            cw = math.ceil(src_h * profile.min_aspect)
        elif aspect > profile.max_aspect:
            ch = math.ceil(src_w / profile.max_aspect)

    # Escala global del lienzo (el contenido va dentro y se escala igual).
    f_down = 1.0
    if profile.max_width:
        f_down = min(f_down, profile.max_width / cw)
    if profile.max_long_side:
        f_down = min(f_down, profile.max_long_side / max(cw, ch))
    f_up = 1.0
    if profile.min_width:
        f_up = max(f_up, profile.min_width / cw)
    if profile.min_short_side:
        f_up = max(f_up, profile.min_short_side / min(cw, ch))
    if f_up > MAX_UPSCALE:
        raise NotAdaptableError(
            "La imagen o el video es demasiado pequeño para esta plataforma "
            f"(habría que ampliarlo más de {MAX_UPSCALE:.0f}x y se vería borroso).",
            code="demasiado_pequeno",
        )
    factor = (f_up if f_up > 1.0 else f_down) * shrink

    if exact:
        k2 = max(1, round(k * factor))
        while (p * k2) % step or (q * k2) % step:
            k2 += 1
        out_w, out_h = p * k2, q * k2
    else:
        out_w = _round_to(cw * factor, step)
        out_h = _round_to(ch * factor, step)
        # Corrige el redondeo para no salirse del rango de proporciones.
        for _ in range(8):
            ratio = out_w / out_h
            if ratio < profile.min_aspect:
                out_w += step
            elif ratio > profile.max_aspect:
                out_h += step
            else:
                break

    if shrink < 1.0 and (out_w < profile.min_width or min(out_w, out_h) < profile.min_short_side):
        raise NotAdaptableError(
            "No se puede comprimir lo suficiente sin bajar de la resolución mínima.",
            code="no_comprimible",
        )

    sf = out_w / cw
    cont_w = min(out_w, _round_to(src_w * sf, step))
    cont_h = min(out_h, _round_to(src_h * sf, step))
    if out_w - cont_w <= step:
        cont_w = out_w
    if out_h - cont_h <= step:
        cont_h = out_h
    x = (out_w - cont_w) // 2 // step * step
    y = (out_h - cont_h) // 2 // step * step
    return Layout(out_w, out_h, cont_w, cont_h, x, y)
