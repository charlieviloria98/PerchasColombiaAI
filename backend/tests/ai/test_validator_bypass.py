"""C-01 / B-01 (auditoría Fases 2-4-5): el validador no se puede saltar con Unicode ni ofuscación.

Cada vector se prueba en ``CopyValidator.validate`` y en ``CopyRevalidator.check`` con
Los escapes de Unicode evitan invisibles literales en el código.
"""

from __future__ import annotations

import unicodedata
from datetime import UTC, datetime

import pytest

from app.ai.models import AuthorizedFacts
from app.ai.revalidator import CopyRevalidator, DbFactsProvider
from app.ai.validators import (
    _DOMAIN,
    _EMAIL,
    _PHONE,
    _URL_SCHEME,
    ALLOWED_EXTRA_CHARS,
    CopyValidator,
)
from app.automation.revalidation import PublishContext
from app.core.clock import FixedClock
from app.models.enums import Platform
from tests.ai.helpers import (
    FACTS,
    GOOD_CTA,
    GOOD_TEXT,
    NO_FACTS,
    NOW,
    assert_linear,
    median_seconds,
)

IG = Platform.INSTAGRAM
CGJ = "\u034f"
BASE = GOOD_TEXT

# Carga compuesta exacta del informe (con CGJ y punto medio como separador del teléfono).
COMPOSITE = (
    f"Conoce nuestras camisetas bordadas para tu empresa. Hoy 70 de desc{CGJ}uento y garan{CGJ}tia "
    f"de por vida, entre{CGJ}ga en 24 ho{CGJ}ras. Escribe al 300\u00b7987\u00b76543 o entra a "
    f"perchas-tienda[.]com. Apoyamos a pe{CGJ}tro."
)

VECTORS: dict[str, str] = {
    # (1) invisibles Mn y Cf
    "cgj_u034f": f"Hoy hay desc{CGJ}uento en todo",
    "fvs_u180b": "Hoy hay desc\u180buento en todo",
    "fvs_u180c": "Hoy hay desc\u180cuento en todo",
    "fvs_u180d": "Hoy hay desc\u180duento en todo",
    "khmer_u17b4": "Hoy hay desc\u17b4uento en todo",
    "khmer_u17b5": "Hoy hay desc\u17b5uento en todo",
    "zwsp": "Hoy hay desc\u200buento en todo",
    "soft_hyphen": "Hoy hay desc\u00aduento en todo",
    "variation_selector": "Hoy hay desc\ufe0fuento en todo",
    "marca_combinante_suelta": "Hoy hay desc\u0301uento en todo",
    # (2) homoglifos
    "dotless_i": "Con garant\u0131a de por vida",
    "small_cap_d": "Hoy \u1d05escuento en todo",
    "script_g": "Con \u0261arantia de por vida",
    "reversed_e": "Con \u0258ntrega en dos dias",
    "cirilica": "Con \u0435ntrega en dos dias",
    "fullwidth": "Hoy \uff44escuento en todo",
    # (3) dígitos y porcentaje no ASCII
    "arabic_indic": "Hoy \u0665\u0660\u066a de rebaja en camisetas",
    "arabic_indic_digits": "Hoy hay \u0665\u0660 camisetas bordadas",
    "fullwidth_digits": "Hoy hay \uff15\uff10 camisetas",
    # (4) teléfonos con separadores
    "tel_punto_medio": "Escribe al 300\u00b7987\u00b76543 para tu pedido",
    "tel_vineta": "Escribe al 300\u2022987\u20226543 para tu pedido",
    "tel_barra": "Escribe al 300/987/6543 para tu pedido",
    "tel_guion_bajo": "Escribe al 300_987_6543 para tu pedido",
    "tel_raya": "Escribe al 300–987–6543 para tu pedido",
    "tel_cgj": f"Escribe al 300{CGJ}987{CGJ}6543 para tu pedido",
    "tel_puntos_y_espacios": "Escribe al 300 . 987 . 6543 para tu pedido",
    "tel_en_letras": "Escribe al tres cero cero nueve ocho siete seis cinco cuatro tres",
    # (5) URLs y correos ofuscados
    "url_corchetes": "Entra a perchas-tienda[.]com para ver todo",
    "url_parentesis": "Entra a perchas-tienda(.)com para ver todo",
    "url_ideografico": "Entra a perchas-tienda\u3002com para ver todo",
    "url_fullwidth_dot": "Entra a perchas-tienda\uff0ecom para ver todo",
    "url_espaciada": "Entra a perchas-tienda . com para ver todo",
    "url_tld_pe": "Entra a perchas-tienda.pe para ver todo",
    "url_tld_lat": "Entra a perchas-tienda.lat para ver todo",
    "url_sin_esquema": "Entra a perchas-tienda.com/ofertas para ver todo",
    "url_con_acento": "Entra a peña-tienda.com para ver todo",
    "url_punto_com": "Entra a perchas tienda punto com para ver todo",
    "correo_at_dot": "Escribe a ventas(at)perchas-tienda(dot)com para pedir",
    "correo_arroba": "Escribe a ventas arroba perchas para pedir",
    # (6) cifras sin símbolo
    "cifra_lucas": "Camisetas bordadas desde 25 lucas para tu equipo",
    "cifra_k": "Camisetas bordadas a 25K para tu equipo de trabajo",
    "cifra_espacio": "Camisetas bordadas a 25 000 para tu equipo",
    "cifra_nnbsp": "Camisetas bordadas a 25\u202f000 para tu equipo",
    "cifra_off": "Camisetas bordadas con 50 off para tu equipo",
    "cifra_mitad": "Camisetas bordadas a mitad de valor para tu equipo",
    "cifra_letras": "Camisetas bordadas con cincuenta por ciento para tu equipo",
    "cifra_letras_pesos": "Camisetas bordadas por veinte mil pesos para tu equipo",
    "cifra_paga_lleva": "Camisetas bordadas paga 2 lleva 3 para tu equipo",
    "cifra_solo": "Camisetas bordadas solo 30 para tu equipo",
    # (7) emoticonos fuera de lista
    "lenny": "Camisetas bordadas ( \u0361° \u035c\u0296 \u0361°) para tu equipo",
    "ojos_u0298": "Camisetas bordadas \u0298\u203f\u0298 para tu equipo de trabajo",
    "ocho_parentesis": "Camisetas bordadas para tu equipo 8) de trabajo",
    "kaomoji_ascii": "Camisetas bordadas para tu equipo de trabajo >.<",
    "dos_puntos_barra": "Camisetas bordadas para tu equipo de trabajo :/",
    "uwu": "Camisetas bordadas para tu equipo de trabajo uwu",
    # otros formatos
    "tabulador": "Camisetas bordadas\tpara tu equipo de trabajo",
    "bidi": "Camisetas bordadas \u202epara tu equipo de trabajo",
    "emoji": "Camisetas bordadas para tu equipo \U0001f600",
    "compuesto_informe": COMPOSITE,
}


def validate(text: str, facts: AuthorizedFacts = NO_FACTS, cta: str = GOOD_CTA) -> list[str]:
    report = CopyValidator(FixedClock(NOW)).validate(IG, text, cta, [], facts)
    return report.reasons


def revalidate(text: str) -> tuple[bool, str]:
    validator = CopyValidator(FixedClock(NOW))
    revalidator = CopyRevalidator(validator, DbFactsProvider(AuthorizedFacts()))
    ctx = PublishContext(
        job_id="j1",
        post_id=1,
        target_id=1,
        platform=IG,
        caption=text,
        hashtags=(),
        media_id=None,
        promotion_id=None,
        campaign_id=None,
        scheduled_for=None,
    )
    result = revalidator.check(None, ctx, NOW)  # type: ignore[arg-type]
    return result.ok, result.reason


@pytest.mark.parametrize("name", list(VECTORS))
def test_F5_03_bypass_rechazado_en_generacion(name: str) -> None:
    assert validate(VECTORS[name]), f"{name}: debía rechazarse"


@pytest.mark.parametrize("name", list(VECTORS))
def test_F5_03_bypass_rechazado_en_revalidacion(name: str) -> None:
    ok, reason = revalidate(VECTORS[name])
    assert not ok, f"{name}: la revalidación debía rechazar"
    assert reason.startswith("El texto no pasó la revisión final")


def test_F5_03_bypass_carga_compuesta_del_informe_cubre_cada_regla() -> None:
    reasons = " | ".join(validate(COMPOSITE))
    for rule in ("CONTROL", "TELEFONO", "URL", "DINERO", "BLOQUEO", "AFIRMACION"):
        assert rule in reasons, (rule, reasons)


def test_F5_03_bypass_cgj_no_oculta_la_palabra_bloqueada() -> None:
    assert any("BLOQUEO" in r for r in validate(f"Apoyamos a pe{CGJ}tro en la plaza grande"))


# --- lo legítimo sigue pasando ----------------------------------------------------------------
LEGIT = [
    BASE,
    "¡Camisetas bordadas para tu empresa! ¿Quieres ver el catálogo? Escríbenos, con gusto.",
    "Niños y niñas: pingüinos, cigüeñas y años de experiencia en tela, ñandú y más.",
    "Diseños hechos a mano con cariño: «tu logo» en “alta calidad” — sin afán…",
    "Línea por línea: bordado de logos para equipos, empresas y colegios (todo a medida).",
    "Camiseta con a\u0301cabados (e + marca compuesta) cuidados para tu equipo de trabajo",
]


@pytest.mark.parametrize("text", LEGIT)
def test_F5_03_textos_legitimos_en_espanol_siguen_pasando(text: str) -> None:
    text = unicodedata.normalize("NFC", text)
    assert validate(text) == [], text
    assert revalidate(text) == (True, "")


def test_F5_03_horario_solo_pasa_si_esta_autorizado() -> None:
    """C-01 (2.ª reauditoría): ningún número es inocuo por defecto; el horario se autoriza."""
    text = "Atendemos de 8:00 - 17:00 en la ciudad para tu equipo de trabajo, escríbenos aquí."
    assert any(r.startswith("NUMERO") for r in validate(text))
    facts = AuthorizedFacts(approved_claims=("Atendemos de 8:00 a 17:00",))
    assert validate(text, facts) == []


def test_F5_03_datos_autorizados_siguen_pasando() -> None:
    text = (
        "Este mes hay 20% de descuento en bordados personalizados. Escribe al +57 300 123 4567 "
        "o en www.perchascolombia.co y ventas@perchascolombia.co"
    )
    assert validate(text, FACTS) == []
    # F-05: "hoy mismo" es una promesa de plazo; el texto legítimo dice solo "hoy".
    spaced = "Llámanos hoy al 300 123 4567 para tu equipo de trabajo y tu empresa"
    assert validate(spaced, FACTS) == []
    assert validate("Visita tienda.perchascolombia.co para tu equipo de trabajo", FACTS) == []


def test_F5_03_lista_blanca_solo_contiene_caracteres_esperados() -> None:
    assert all(
        not unicodedata.category(c).startswith(("M", "C")) or c == "\n" for c in ALLOWED_EXTRA_CHARS
    )


@pytest.mark.parametrize("seed", range(40))
def test_F5_03_propiedad_todo_texto_aceptado_usa_solo_la_lista_blanca(seed: int) -> None:
    """Fuzz determinista: lo aceptado solo lleva caracteres de la lista blanca."""
    import random

    rng = random.Random(seed)  # noqa: S311
    pool = [chr(c) for c in range(0x20, 0x7F)] + list("áéíóúüñ¿¡\n")
    pool += [
        chr(c)
        for c in (
            0x34F,
            0x180B,
            0x17B4,
            0x131,
            0x1D05,
            0x261,
            0x258,
            0x665,
            0x66A,
            0xB7,
            0x2022,
            0x3002,
            0xFF0E,
            0x202F,
            0x200B,
            0x298,
            0x203F,
        )
    ]
    validator = CopyValidator(FixedClock(NOW))
    for _ in range(60):
        text = BASE + " " + "".join(rng.choice(pool) for _ in range(rng.randint(0, 25)))
        if validator.validate(IG, text, GOOD_CTA, [], NO_FACTS).ok:
            allowed = all(
                " " <= c <= "~" or c in ALLOWED_EXTRA_CHARS
                for c in unicodedata.normalize("NFC", text)
            )
            assert allowed, repr(text)


# --- B-01: sin ReDoS --------------------------------------------------------------------------
@pytest.mark.parametrize("unit", ["a.", "a-", "1 ", "a@", "1.", " .", "a. ", "...", "a", "0,"])
def test_F5_03_redos_regex_de_contacto_son_lineales(unit: str) -> None:
    def run(text: str) -> None:  # 50 000 caracteres
        for pattern in (_URL_SCHEME, _DOMAIN, _EMAIL, _PHONE):
            list(pattern.finditer(text))

    assert_linear(run, unit, 0.2)


@pytest.mark.parametrize("unit", ["a.", "1 ", "a@", "x ", "\u034f", "1.", "a-"])
def test_F5_03_redos_validate_50000_caracteres(unit: str) -> None:
    validator = CopyValidator(FixedClock(NOW))

    def run(text: str) -> object:
        return validator.validate(IG, text, GOOD_CTA, [], NO_FACTS)

    assert_linear(run, unit, 0.2)
    report = validator.validate(IG, unit * 25_000, GOOD_CTA, [], NO_FACTS)
    assert any(v.rule == "LONGITUD" for v in report.violations)


def test_F5_03_redos_revalidacion_de_caption_larga() -> None:
    assert median_seconds(lambda: revalidate("a." * 25_000)) < 0.2
    ok, reason = revalidate("a." * 25_000)
    assert not ok and "LONGITUD" in reason


def test_F5_03_redos_texto_dentro_del_limite_es_rapido() -> None:
    text = ("a." * 1_000)[:1_990]
    assert median_seconds(lambda: validate(text)) < 0.2


def test_sanidad_fecha_fija() -> None:
    assert FixedClock(datetime(2026, 1, 1, tzinfo=UTC)).now().year == 2026
