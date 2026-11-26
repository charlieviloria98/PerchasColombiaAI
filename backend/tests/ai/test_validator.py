"""F5-03 y F5-05: validador determinista (>= 60 casos, barrido de emojis, reloj en la vigencia)."""

from __future__ import annotations

import dataclasses
import random
import sys
import unicodedata
from datetime import timedelta

import pytest

from app.ai.emoji import ALLOWED_SYMBOLS, find_emojis, has_emoji
from app.ai.models import AuthorizedFacts
from app.ai.validators import (
    MAX_HASHTAGS_BY_PLATFORM,
    AnalysisValidator,
    CopyValidator,
    ValidationReport,
)
from app.core.clock import FixedClock
from app.models.enums import Platform
from tests.ai.helpers import (
    BOGOTA,
    FACTS,
    GOOD_CTA,
    GOOD_TAGS,
    GOOD_TEXT,
    NO_FACTS,
    NOW,
    PROMO,
    PROMO_END,
    good_copy,
)

IG = Platform.INSTAGRAM


def check(
    text: str = GOOD_TEXT,
    *,
    cta: str = GOOD_CTA,
    tags: list[str] | None = None,
    facts: AuthorizedFacts = NO_FACTS,
    platform: Platform = IG,
    stop: str | None = None,
    validator: CopyValidator | None = None,
) -> ValidationReport:
    v = validator or CopyValidator(FixedClock(NOW))
    return v.validate(
        platform, text, cta, GOOD_TAGS if tags is None else tags, facts, stop_reason=stop
    )


def rules(report: ValidationReport) -> set[str]:
    return {v.rule for v in report.violations}


def test_F5_03_texto_normal_pasa() -> None:
    assert check().ok
    assert check(facts=FACTS).ok


# --- (a) emojis ---------------------------------------------------------------------------------
EMOJIS = [
    "\U0001f600",  # carita
    "\U0001f389",  # fiesta
    "❤️",  # corazon con selector
    "❤",  # corazon sin selector
    "\U0001f44d\U0001f3fd",  # pulgar con tono de piel
    "\U0001f468\u200d\U0001f469\u200d\U0001f467",  # familia (ZWJ)
    "\U0001f1e8\U0001f1f4",  # bandera de Colombia (indicadores regionales)
    "\U0001f1e8",  # un solo indicador regional
    "1️⃣",  # keycap 1
    "#️⃣",  # keycap #
    "⃣",  # combinador suelto
    "©️",  # (c) con FE0F
    "©",
    "®",
    "™",
    "★",  # estrella negra
    "✓",  # check
    "✔️",
    "⭐",
    "☀",
    "⚡",
    "⌚",
    "⏰",
    "▶",
    "◀",
    "➡️",
    "⬆",
    "\U0001f525",
    "\U0001f197",
    "\U0001f170",
    "\U0001f201",
    "㊗",
    "〰",
    "‼",
    "⁉",
    "ℹ",
    "Ⓜ",
    "\U0001f9ff",
    "\U0001fa84",
    "\U0001faf6",  # emoji de Unicode reciente
    "\U0001f979",
    "☺",
    "♥",
    "✂",
    "✉",
    "✈",
    "☎",
    "⚽",
    "\U0001f3f3️\u200d\U0001f308",  # bandera arcoiris
    "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f",  # bandera Inglaterra
    "\U0001f3fb",  # tono de piel suelto
    "️",  # selector suelto
    "\u200d",  # ZWJ suelto
    "＃️⃣",  # almohadilla ancha + keycap
    "❤\u200d\U0001f525",  # corazon en llamas (ZWJ)
    "⁣",  # separador invisible (Cf)
]


@pytest.mark.parametrize("emoji", EMOJIS, ids=[f"U+{ord(e[0]):04X}" for e in EMOJIS])
def test_F5_03_emoji_rechazado_en_texto_cta_y_hashtags(emoji: str) -> None:
    assert has_emoji(emoji) or emoji in {"⁣"}  # el invisible lo rechaza CONTROL
    assert not check(f"Bordados con acabados cuidados para tu marca {emoji} hoy mismo").ok
    assert not check(cta=f"Escríbenos por mensaje directo {emoji}").ok
    assert not check(tags=[f"#Bordados{emoji}"]).ok


def test_F5_03_emoji_en_texto_da_regla_emoji() -> None:
    assert "EMOJI" in rules(check("Bordados con acabados cuidados para tu marca \U0001f600"))


EMOTICONS = [":)", ":-)", ":(", ":D", ";)", "<3", ":P", "xD", "^^", ":'(", "T_T"]


@pytest.mark.parametrize("emoticon", EMOTICONS)
def test_F5_03_emoticono_ascii_rechazado(emoticon: str) -> None:
    report = check(f"Bordados con acabados cuidados para tu marca {emoticon} hoy mismo")
    assert "EMOJI" in rules(report)


def test_F5_03_emoticono_adicional_configurable_y_no_se_puede_reducir() -> None:
    validator = CopyValidator(FixedClock(NOW), extra_emoticons=["(y)"])
    assert not check("Bordados con acabados cuidados para tu marca (y) hoy", validator=validator).ok
    # No existe forma de quitar los de fábrica
    assert not check("Bordados con acabados cuidados :) para tu marca", validator=validator).ok


def test_F5_03_barrido_completo_de_unicode_todo_simbolo_so_se_rechaza() -> None:
    misses = [
        cp
        for cp in range(sys.maxunicode + 1)
        if not 0xD800 <= cp <= 0xDFFF
        and unicodedata.category(chr(cp)) == "So"
        and chr(cp) not in ALLOWED_SYMBOLS
        and not has_emoji(chr(cp))
    ]
    assert misses == []


def test_F5_03_bloques_emoji_completos_se_rechazan() -> None:
    sampled = [chr(cp) for cp in range(0x1F000, 0x1FB00)]
    sampled += [chr(cp) for cp in range(0x2600, 0x27C0)]
    sampled += [chr(cp) for cp in range(0xFE00, 0xFE10)]
    sampled += [chr(cp) for cp in range(0x1F1E6, 0x1F200)]
    sampled += [chr(cp) for cp in range(0xE0020, 0xE0080)]
    assert all(has_emoji(c) for c in sampled)


def test_F5_03_propiedad_ningun_texto_aceptado_contiene_pictogramas() -> None:
    """Propiedad (sin hypothesis): 1500 textos aleatorios; si pasa, no hay So ni emoji."""
    rng = random.Random(20261126)  # noqa: S311 - semilla fija, no es criptografía
    pool = [
        chr(cp)
        for cp in range(sys.maxunicode + 1)
        if not 0xD800 <= cp <= 0xDFFF and unicodedata.category(chr(cp)) != "Cn"
    ]
    letters = list("abcdefghijklmnopqrstuvwxyz ")
    accepted = 0
    for _ in range(1500):
        extra = [rng.choice(pool) for _ in range(rng.randint(0, 3))]
        sample = list(GOOD_TEXT) + extra
        rng.shuffle(sample)
        text = "".join(sample) + "".join(rng.choice(letters) for _ in range(5))
        if check(text).ok:
            accepted += 1
            assert not any(unicodedata.category(c) == "So" for c in text)
            assert find_emojis(text) == []
    assert accepted > 0


# --- (b) dinero y descuentos ------------------------------------------------------------------
MONEY_BAD = [
    "Llévalo por $48.000 hoy mismo para tu equipo de trabajo",
    "Tenemos 50% de descuento en tus prendas para el equipo",
    "Aprovecha el 2x1 en prendas bordadas para tu empresa",
    "Bordados gratis para tu empresa y tu equipo completo",
    "Una oferta para tu empresa y tu equipo de trabajo",
    "Por 45000 pesos tienes tu prenda bordada con tu logo",
    "Desde 30 mil pesos tu prenda personalizada y bordada",
    "Pagas en COP y recibes tu prenda bordada con acabados",
    "Cuesta USD 20 cada prenda bordada para tu empresa",
    "Una rebaja para tu empresa con bordados de calidad",
    "Tendrás un descuento del 70 % en tu prenda bordada",
    "Hoy ３０％ menos en bordados para tu empresa y tu equipo",
    "Con 20 por ciento menos en bordados para tu equipo",
    "Gran promoción de bordados para tu empresa y tu equipo",
    "Ahorra en tus uniformes bordados con acabados cuidados",
    "Prendas por 1.250.000 con bordado incluido para tu equipo",
    "Mira nuestros precios en bordados para tu empresa",
    "Paga en cuotas tus prendas bordadas para tu empresa",
    "Cuesta €20 cada prenda bordada para tu empresa y equipo",
]


@pytest.mark.parametrize("text", MONEY_BAD)
def test_F5_03_f5_05_dinero_inventado_se_rechaza(text: str) -> None:
    assert "DINERO" in rules(check(text, facts=NO_FACTS))
    assert "DINERO" in rules(check(text, facts=FACTS))  # tampoco con otros datos autorizados


def test_F5_05_cifras_autorizadas_se_aceptan_solo_si_coinciden_exactamente() -> None:
    ok_text = "Este mes hay 20% de descuento en bordados personalizados para tu equipo"
    assert check(ok_text, facts=FACTS).ok
    assert not check(ok_text.replace("20%", "21%"), facts=FACTS).ok
    assert not check(ok_text.replace("20%", "120%"), facts=FACTS).ok
    assert check("Tu prenda bordada por $45.000 con acabados cuidados", facts=FACTS).ok
    for wrong in ("$45.001", "$450.000", "$5.000", "$4.500"):
        assert not check(f"Tu prenda bordada por {wrong} con acabados cuidados", facts=FACTS).ok


def test_F5_05_el_texto_libre_no_amplia_lo_autorizado() -> None:
    """Una cifra del documento maestro (texto libre) no autoriza nada: solo lo estructurado."""
    assert not check("Tu prenda bordada con 90% de descuento para tu equipo", facts=FACTS).ok


def test_F5_03_promocion_vence_a_las_2359_y_a_las_0000_se_rechaza() -> None:
    text = "Este mes hay 20% de descuento en bordados personalizados para tu equipo"
    inside = FixedClock(PROMO_END)  # 23:59 exacto: aún vigente
    assert check(text, facts=FACTS, validator=CopyValidator(inside)).ok
    after = FixedClock(PROMO_END + timedelta(minutes=1))  # 00:00 del día siguiente
    assert after.now().astimezone(BOGOTA).hour == 0
    assert not check(text, facts=FACTS, validator=CopyValidator(after)).ok
    inactive = dataclasses.replace(FACTS, promotions=(dataclasses.replace(PROMO, active=False),))
    assert not check(text, facts=inactive).ok
    before = FixedClock(PROMO.valid_from - timedelta(seconds=1))
    assert not check(text, facts=FACTS, validator=CopyValidator(before)).ok


# --- (c) afirmaciones sin respaldo --------------------------------------------------------------
CLAIMS_BAD = [
    "Tienes garantía total en tus prendas bordadas con acabados",
    "Entrega en dos días de tus prendas bordadas para tu equipo",
    "Hacemos envío gratis de tus prendas bordadas a tu empresa",
    "Somos el mejor taller de bordados para tu empresa y equipo",
    "Un diseño único para tu empresa y tu equipo de trabajo",
    "Calidad al 100% en tus prendas bordadas para tu equipo",
    "Tenemos disponibilidad inmediata de prendas para tu equipo",
    "Hecho en algodón de buena calidad para tu equipo de trabajo",
    "Tela de poliéster resistente para el uniforme de tu equipo",
    "Prendas con lycra cómoda para el uniforme de tu equipo",
    "Listo en 24 horas con bordado para tu equipo de trabajo",
    "Stock limitado de prendas bordadas para tu equipo de trabajo",
    "Líderes del mercado en bordados para tu equipo de trabajo",
]


@pytest.mark.parametrize("text", CLAIMS_BAD)
def test_F5_03_afirmaciones_sin_respaldo_se_rechazan(text: str) -> None:
    assert not check(text, facts=NO_FACTS).ok


def test_F5_05_afirmaciones_y_materiales_autorizados() -> None:
    assert check("Prendas en algodón con bordado para tu equipo de trabajo", facts=FACTS).ok
    assert check("Garantía de 30 días en costuras para tu equipo de trabajo", facts=FACTS).ok
    assert not check("Garantía de 60 días en costuras para tu equipo de trabajo", facts=FACTS).ok
    assert not check("Prendas en poliéster con bordado para tu equipo de trabajo", facts=FACTS).ok


# --- (d) lista de bloqueo -----------------------------------------------------------------------
BLOCKED = [
    "Esto es una mierda de verdad para tu equipo de trabajo",
    "Prendas m13rd4 para tu empresa y para tu equipo",
    "Apoya al partido con prendas bordadas para tu equipo",
    "Hablamos de política con prendas para tu equipo",
    "Diseños con la imagen de Petro para tu equipo de trabajo",
    "Ideal para curar tu estilo con prendas para tu equipo",
    "Prendas para tu equipo con una puuuta idea bordada",
    "Una pistola bordada para tu equipo y tu empresa",
]


@pytest.mark.parametrize("text", BLOCKED)
def test_F5_03_lista_de_bloqueo_con_normalizacion(text: str) -> None:
    assert "BLOQUEO" in rules(check(text))


def test_F5_03_bloqueo_configurable_solo_se_amplia() -> None:
    validator = CopyValidator(FixedClock(NOW), extra_blocklist=["CompetidorX"])
    assert not check("Mejor que competidorx en bordados para tu equipo", validator=validator).ok
    assert not check("Una pistola bordada para tu equipo de trabajo", validator=validator).ok


# --- (e)(f)(g) URLs, teléfonos, correos y menciones ---------------------------------------------
URLS_BAD = [
    "Compra en https://evil.com/oferta con prendas para tu equipo",
    "Visita www.tienda-falsa.net hoy con prendas para tu equipo",
    "Entra a bit.ly/3abc para ver prendas para tu equipo",
    "Visita perchascolombia.co.evil.com para ver prendas bordadas",
    "Visita perchascolombia.co@evil.com para ver prendas bordadas",
    "Mira linktr.ee/falso para ver prendas bordadas para tu equipo",
    "Escríbenos en wa.me/573009999999 para ver prendas bordadas",
    "Visita perchascolombia punto com para ver prendas bordadas",
    "Ingresa a https://user:pw@perchascolombia.co para tu equipo",
]


@pytest.mark.parametrize("text", URLS_BAD)
def test_F5_03_urls_fuera_de_la_lista_blanca(text: str) -> None:
    assert not check(text, facts=FACTS).ok


def test_F5_03_urls_autorizadas() -> None:
    for ok_text in (
        "Conoce más en https://perchascolombia.co/bordados para tu equipo de trabajo",
        "Conoce más en www.perchascolombia.co para tu equipo de trabajo",
        "Conoce más en tienda.perchascolombia.co para tu equipo de trabajo",
        "Escríbenos en wa.me/573001234567 para tu equipo de trabajo y tu empresa",
    ):
        assert check(ok_text, facts=FACTS).ok, ok_text


PHONES_BAD = ["3109998877", "310 999 8877", "+57 310 999 8877", "6012345678", "(1) 234 5678"]


@pytest.mark.parametrize("phone", PHONES_BAD)
def test_F5_03_telefono_ajeno_se_rechaza(phone: str) -> None:
    assert "TELEFONO" in rules(
        check(f"Escríbenos al {phone} para tu equipo de trabajo", facts=FACTS)
    )


@pytest.mark.parametrize(
    "phone", ["3001234567", "300 123 4567", "+57 300 123 4567", "300-123-4567", "(300) 123 45 67"]
)
def test_F5_03_telefono_oficial_se_acepta(phone: str) -> None:
    assert check(f"Escríbenos al {phone} para tu equipo de trabajo", facts=FACTS).ok


def test_F5_03_correos_y_menciones() -> None:
    assert check("Escribe a ventas@perchascolombia.co para tu equipo de trabajo", facts=FACTS).ok
    assert "CORREO" in rules(
        check("Escribe a otro@falso.com para tu equipo de trabajo", facts=FACTS)
    )
    assert check("Síguenos en @perchascolombia para ver prendas bordadas", facts=FACTS).ok
    assert "MENCION" in rules(
        check("Síguenos en @tienda_falsa para ver prendas bordadas", facts=FACTS)
    )


# --- (h) longitud, hashtags ---------------------------------------------------------------------
def test_F5_03_longitud_por_red() -> None:
    long_text = ("Bordados con acabados cuidados para tu marca y para tu equipo. " * 40)[:2100]
    assert "LONGITUD" in rules(check(long_text))
    mid = ("Bordados con acabados cuidados para tu marca y para tu equipo. " * 12)[:700]
    assert "LONGITUD" in rules(check(mid, platform=Platform.WHATSAPP, tags=[]))
    assert "LONGITUD" not in rules(check(mid, platform=IG))
    assert "LONGITUD" in rules(check(cta="Escríbenos " * 30))


def test_F5_03_hashtags_validos_y_limites_por_red() -> None:
    for bad in ("Bordados", "#", "#a", "#con espacio", "#123", "#bordados!", "#Bor-dados", "##x"):
        assert "HASHTAG" in rules(check(tags=[bad])), bad
    assert "HASHTAG" in rules(check(tags=["#Bordados", "#bordados"]))  # repetido
    many = [f"#Etiqueta{n}" for n in range(11)]
    assert "HASHTAG" in rules(check(tags=many))
    for platform, limit in MAX_HASHTAGS_BY_PLATFORM.items():
        tags = [f"#Etiqueta{chr(97 + n)}" for n in range(limit)]
        assert "HASHTAG" not in rules(check(tags=tags, platform=platform))
        assert "HASHTAG" in rules(check(tags=[*tags, "#Extra"], platform=platform))
    assert "HASHTAG" in rules(check("Bordados con acabados #Oferta para tu equipo de trabajo"))
    assert "DINERO" in rules(check(tags=["#OfertaEspecial"]))
    assert "DINERO" in rules(check(tags=["#Descuento"]))


# --- (i) idioma, (j) caracteres, (k) stop_reason -----------------------------------------------
def test_F5_03_idioma() -> None:
    assert "IDIOMA" in rules(
        check("Custom embroidery for your team and your brand with the best finish")
    )
    assert "IDIOMA" in rules(check("Вышивка для вашей команды и вашего бренда с хорошей отделкой"))
    assert "IDIOMA" in rules(check("为您的团队和品牌提供定制刺绣服务的好选择"))


CONTROL = ["\u200b", "\u202e", "\x00", "\t", "­", "\ufeff", " ", "\u2066", "\u200f"]


@pytest.mark.parametrize("char", CONTROL, ids=[f"U+{ord(c):04X}" for c in CONTROL])
def test_F5_03_caracteres_de_control_bidi_y_ancho_cero(char: str) -> None:
    assert "CONTROL" in rules(check(f"Bordados con acabados{char} cuidados para tu marca"))


@pytest.mark.parametrize("stop", ["max_tokens", "refusal", "pause_turn"])
def test_F5_03_stop_reason_distinto_de_end_turn_se_descarta(stop: str) -> None:
    assert "STOP_REASON" in rules(check(stop=stop))
    assert check(stop="end_turn").ok


def test_F5_03_vacios() -> None:
    assert "VACIO" in rules(check(""))
    assert "VACIO" in rules(check(cta=""))


def test_F5_03_no_hay_forma_de_desactivar_el_validador() -> None:
    import inspect

    params = inspect.signature(CopyValidator.__init__).parameters
    assert set(params) == {"self", "clock", "extra_blocklist", "extra_emoticons"}
    validate_params = set(inspect.signature(CopyValidator.validate).parameters)
    assert not {"disable", "skip", "enabled", "strict"} & validate_params


def test_F5_03_validate_copy_usa_el_modelo_de_salida() -> None:
    validator = CopyValidator(FixedClock(NOW))
    assert validator.validate_copy(good_copy(), NO_FACTS).ok
    assert not validator.validate_copy(good_copy(text="Texto con 50% de descuento hoy"), FACTS).ok


# --- análisis -----------------------------------------------------------------------------------
def _rec(**changes: object) -> object:
    from app.ai.models import Recommendation, SupportingData

    base: dict[str, object] = {
        "title": "Probar más videos cortos",
        "proposal": "Aumentar de forma gradual los videos cortos durante dos semanas.",
        "supporting_data": [SupportingData(metric="alcance", observation="Mayor alcance medio.")],
        "confidence": "baja",
        "caveats": "Muestra pequeña; es una asociación observada.",
    }
    base.update(changes)
    return Recommendation(**base)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "proposal",
    [
        "Publicar más videos porque generan más alcance en la audiencia.",
        "El video provoca más interacción, así que conviene publicar más.",
        "Gracias a los reels aumentó el alcance, por eso hay que publicar más.",
        "Esto demuestra que los videos funcionan mejor que las imágenes.",
        "Debido a la hora de publicación el alcance es mayor.",
    ],
)
def test_F5_03_analisis_rechaza_afirmaciones_causales(proposal: str) -> None:
    report = AnalysisValidator().validate(_rec(proposal=proposal))  # type: ignore[arg-type]
    assert "CAUSALIDAD" in rules(report)


def test_F5_03_analisis_no_propone_precios_ni_descuentos_ni_emojis() -> None:
    v = AnalysisValidator()
    assert "DINERO" in rules(v.validate(_rec(proposal="Crear un descuento semanal.")))  # type: ignore[arg-type]
    assert "DINERO" in rules(v.validate(_rec(proposal="Bajar el precio de los polos.")))  # type: ignore[arg-type]
    assert "EMOJI" in rules(v.validate(_rec(title="Probar videos \U0001f525")))  # type: ignore[arg-type]
    assert v.validate(_rec()).ok  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "caveat",
    [
        "Son pocos datos y no demuestra una causa.",
        "Esta asociación no implica causalidad.",
        "Los datos no prueban una relación de causa y efecto.",
        "Sin establecer una causa clara, se observa coincidencia.",
    ],
)
def test_F5_03_analisis_permite_negar_explicitamente_la_causalidad(caveat: str) -> None:
    assert AnalysisValidator().validate(_rec(caveats=caveat)).ok  # type: ignore[arg-type]


def test_F5_03_analisis_la_negacion_no_deja_pasar_otras_afirmaciones_causales() -> None:
    texto = "No demuestra una causa, pero el video provoca más alcance."
    assert "CAUSALIDAD" in rules(AnalysisValidator().validate(_rec(caveats=texto)))  # type: ignore[arg-type]
