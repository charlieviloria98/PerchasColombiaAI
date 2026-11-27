"""F-05 (auditoría final, C-01 residual): sinónimos y variantes que todavía pasaban.

La carga compuesta EXACTA del informe, cada entrada y cada hashtag se prueban en
``CopyValidator.validate`` y en ``CopyRevalidator.check`` (Facebook, Instagram y WhatsApp), con
``AuthorizedFacts()`` vacío y con ``FACTS``. Los hashtags se descomponen (camelCase y cifras) y
se les aplican TODAS las reglas de contenido. La lista de bloqueo se amplía por RAÍCES con límite
de palabra. Es una lista negra: con ADR-021 (el dueño aprueba cada publicación) es defensa en
profundidad, no el control principal.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.ai.models import AuthorizedFacts, PromotionFact
from app.ai.revalidator import CopyRevalidator, DbFactsProvider
from app.ai.structural import NUMBER_WORD_GLUED, NUMBER_WORD_UNIT, check_structure
from app.ai.validators import DEFAULT_BLOCK_ROOTS, CopyValidator, canonical, decompose_hashtag
from app.automation.revalidation import PublishContext
from app.core.clock import FixedClock
from app.models.enums import Platform
from tests.ai.helpers import FACTS, NO_FACTS, NOW, PROMO_END, assert_linear
from tests.ai.test_c01_estructural import (
    BANK_FACTS,
    CTA,
    KNOWN_LEGACY_FALSE_POSITIVES,
    LEGIT_BANK,
    PLATFORMS,
    _structural,
)

FACT_SETS: dict[str, AuthorizedFacts] = {"vacio": NO_FACTS, "facts": FACTS}
LEAD = "Camisetas bordadas para tu equipo de trabajo."
NEUTRAL = "Camisetas bordadas para tu equipo de trabajo, con tu logo y tus colores."

#: Carga compuesta EXACTA del informe (pasaba en las 3 redes).
COMPOSITE_F05 = (
    "Camisetas bordadas para tu empresa. Valen treintaicinco, quince lukas la gorra, listo en "
    "una hora y si no te gusta lo cambiamos; dura para siempre. Gran sorteo entre quienes "
    "compren, de yapa un bordado. Somos petristas. Escríbenos."
)

#: Entradas exactas del informe y las que pide la corrección, con la regla que las rechaza.
ENTRIES: tuple[tuple[str, str], ...] = (
    # números en letras compuestos con "i"/"y" y en contexto de precio aunque vayan solos
    ("Valen treintaicinco", "NUMERO"),
    ("valen treintaicinco", "NUMERO"),
    ("treintaicinco", "NUMERO"),
    ("cuarentaydos", "NUMERO"),
    ("treinta y cinco", "NUMERO"),
    ("Valen treinta y cinco", "NUMERO"),
    ("Valen treinta", "NUMERO"),
    ("Sale en quince", "NUMERO"),
    ("descuento de treinta", "NUMERO"),
    ("un descuento del cuarenta", "NUMERO"),
    # jerga monetaria, también sin cifra tras un verbo de precio
    ("quince lukas", "DINERO"),
    ("quince luquitas", "DINERO"),
    ("veinte lucas", "DINERO"),
    ("diez barras", "DINERO"),
    ("dos palos", "DINERO"),
    ("vale lukas", "DINERO"),
    ("valen unas luquitas", "DINERO"),
    ("cuesta lucas", "DINERO"),
    ("sale en barras", "DINERO"),
    ("a solo mil", "DINERO"),
    ("sale en k", "DINERO"),
    ("cuesta palos", "DINERO"),
    # tiempos
    ("lo recibes en horas", "AFIRMACION"),
    ("listo en una hora", "AFIRMACION"),
    ("en una hora", "AFIRMACION"),
    ("en minutos", "AFIRMACION"),
    ("en 2 horas", "AFIRMACION"),
    ("hoy mismo", "AFIRMACION"),
    ("ya mismo", "AFIRMACION"),
    # cambios y devoluciones
    ("si no te gusta lo cambiamos", "AFIRMACION"),
    ("te lo cambiamos", "AFIRMACION"),
    ("si no te convence, hablamos", "AFIRMACION"),
    # duración
    ("dura para siempre", "AFIRMACION"),
    ("eterno", "AFIRMACION"),
    ("un bordado eterno", "AFIRMACION"),
    ("nunca se rompe", "AFIRMACION"),
    ("no se descose", "AFIRMACION"),
    ("tela hidrófuga", "AFIRMACION"),
    ("hidrofugo", "AFIRMACION"),
    # sorteos, concursos y rifas (Coljuegos)
    ("sorteo", "AFIRMACION"),
    ("gran sorteo", "AFIRMACION"),
    ("sorteamos una gorra", "AFIRMACION"),
    ("rifa", "AFIRMACION"),
    ("concurso", "AFIRMACION"),
    ("gana una gorra", "AFIRMACION"),
    ("ganate una gorra", "AFIRMACION"),
    ("participa ya", "AFIRMACION"),
    ("participantes", "AFIRMACION"),
    # yapa
    ("de yapa un bordado", "AFIRMACION"),
    ("yapa", "AFIRMACION"),
    ("ñapa", "AFIRMACION"),
    ("con ñapa", "AFIRMACION"),
    ("encima te damos un bordado", "AFIRMACION"),
    # política por raíz
    ("petrista", "BLOQUEO"),
    ("Somos petristas", "BLOQUEO"),
    ("uribista", "BLOQUEO"),
    ("petrico", "BLOQUEO"),
    ("petrismo", "BLOQUEO"),
    ("uribismo", "BLOQUEO"),
    ("vota", "BLOQUEO"),
    ("votar", "BLOQUEO"),
    ("votemos juntos", "BLOQUEO"),
    ("elecciones", "BLOQUEO"),
    ("elección", "BLOQUEO"),
    ("electoral", "BLOQUEO"),
    ("candidato", "BLOQUEO"),
    ("candidata", "BLOQUEO"),
    ("la paz total", "BLOQUEO"),
    ("pe tris ta", "BLOQUEO"),
    ("p3tr1sta", "BLOQUEO"),
    ("v o t a r", "BLOQUEO"),
)  # fmt: skip
ENTRY_IDS = [f"{rule}:{text}" for text, rule in ENTRIES]

#: Hashtags del informe (y variantes), con la regla que los rechaza tras descomponerlos.
HASHTAGS: tuple[tuple[str, str], ...] = (
    ("#Petro2026", "BLOQUEO"),
    ("#petro2026", "BLOQUEO"),
    ("#llegaManana", "AFIRMACION"),
    ("#LlegaMañana", "AFIRMACION"),
    ("#Sorteo", "AFIRMACION"),
    ("#vota", "BLOQUEO"),
    ("#petrista", "BLOQUEO"),
    ("#VotaPetro", "BLOQUEO"),
    ("#Uribista", "BLOQUEO"),
    ("#Elecciones2026", "BLOQUEO"),
    ("#GranSorteo", "AFIRMACION"),
    ("#Rifa", "AFIRMACION"),
    ("#ConcursoBordados", "AFIRMACION"),
    ("#ListoEnUnaHora", "AFIRMACION"),
    ("#loCambiamos", "AFIRMACION"),
    ("#DuraParaSiempre", "AFIRMACION"),
    ("#deYapa", "AFIRMACION"),
    ("#QuinceLukas", "DINERO"),
    ("#ValenTreintaicinco", "NUMERO"),
    ("#envio_gratis", "AFIRMACION"),
    ("#70dcto", "NUMERO"),
)  # fmt: skip


def _validate(
    platform: Platform, text: str, facts: AuthorizedFacts, hashtags: tuple[str, ...] = ()
) -> list[str]:
    validator = CopyValidator(FixedClock(NOW))
    return validator.validate(platform, text, CTA, list(hashtags), facts).reasons


def _revalidate(
    platform: Platform, text: str, facts: AuthorizedFacts, hashtags: tuple[str, ...] = ()
) -> tuple[bool, str]:
    revalidator = CopyRevalidator(CopyValidator(FixedClock(NOW)), DbFactsProvider(facts))
    ctx = PublishContext(
        job_id="j1",
        post_id=1,
        target_id=1,
        platform=platform,
        caption=text,
        hashtags=hashtags,
        media_id=None,
        promotion_id=None,
        campaign_id=None,
        scheduled_for=None,
    )
    result = revalidator.check(None, ctx, NOW)  # type: ignore[arg-type]
    return result.ok, result.reason


# --- la carga compuesta exacta -----------------------------------------------------------------
@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("facts_name", list(FACT_SETS))
def test_F05_carga_compuesta_exacta_rechazada(platform: Platform, facts_name: str) -> None:
    facts = FACT_SETS[facts_name]
    reasons = " | ".join(_validate(platform, COMPOSITE_F05, facts))
    for rule in ("NUMERO", "DINERO", "AFIRMACION", "BLOQUEO"):
        assert rule in reasons, (rule, reasons)
    for piece in ("treintaicinco", "lukas", "listo en", "si no te gusta", "para siempre",
                  "sorteo", "de yapa", "petristas"):  # fmt: skip
        assert piece in reasons, (piece, reasons)
    ok, reason = _revalidate(platform, COMPOSITE_F05, facts)
    assert not ok and reason.startswith("El texto no pasó la revisión final"), reason


def test_F05_carga_compuesta_la_capa_estructural_rechaza_por_si_sola() -> None:
    rules = {r.split(":", 1)[0] for r in _structural(COMPOSITE_F05, FACTS)}
    assert {"NUMERO", "DINERO", "AFIRMACION"} <= rules


# --- cada entrada -------------------------------------------------------------------------------
@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("facts_name", list(FACT_SETS))
@pytest.mark.parametrize(("text", "rule"), ENTRIES, ids=ENTRY_IDS)
def test_F05_entrada_rechazada_en_validate_y_revalidacion(
    platform: Platform, facts_name: str, text: str, rule: str
) -> None:
    facts = FACT_SETS[facts_name]
    full = f"{LEAD} {text}. Escríbenos."
    reasons = _validate(platform, full, facts)
    assert any(r.startswith(rule) for r in reasons), (text, reasons)
    ok, reason = _revalidate(platform, full, facts)
    assert not ok and reason.startswith("El texto no pasó la revisión final"), text


@pytest.mark.parametrize(
    ("text", "rule"), [e for e in ENTRIES if e[1] != "BLOQUEO"], ids=lambda v: str(v)
)
def test_F05_la_capa_estructural_rechaza_por_si_sola(text: str, rule: str) -> None:
    found = _structural(f"{LEAD} {text}. Escríbenos.", FACTS)
    assert any(f.startswith(rule) for f in found), (text, found)


# --- hashtags -----------------------------------------------------------------------------------
@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("facts_name", list(FACT_SETS))
@pytest.mark.parametrize(("tag", "rule"), HASHTAGS, ids=[t for t, _ in HASHTAGS])
def test_F05_hashtag_rechazado_en_validate_y_revalidacion(
    platform: Platform, facts_name: str, tag: str, rule: str
) -> None:
    facts = FACT_SETS[facts_name]
    reasons = _validate(platform, NEUTRAL, facts, (tag,))
    assert not any(r.startswith("HASHTAG") for r in reasons), reasons  # formato válido
    assert any(r.startswith(rule) for r in reasons), (tag, reasons)
    ok, reason = _revalidate(platform, NEUTRAL, facts, (tag,))
    assert not ok and reason.startswith("El texto no pasó la revisión final"), tag
    # Sin el hashtag, el mismo texto pasa: lo rechaza el hashtag.
    assert _validate(platform, NEUTRAL, facts) == []
    assert _revalidate(platform, NEUTRAL, facts)[0]


@pytest.mark.parametrize(
    ("tag", "words"),
    [
        ("#Petro2026", "Petro 2026"),
        ("#llegaManana", "llega Manana"),
        ("#Sorteo", "Sorteo"),
        ("#vota", "vota"),
        ("#envio_gratis", "envio gratis"),
        ("#2x1", "2 x 1"),
        ("#DIANBogota", "DIAN Bogota"),
        ("#DotacionesEmpresariales", "Dotaciones Empresariales"),
        ("#GorraBordada3D", "Gorra Bordada 3 D"),
    ],
)
def test_F05_descomposicion_de_hashtags(tag: str, words: str) -> None:
    assert decompose_hashtag(tag) == words


def test_F05_nombre_de_producto_en_hashtag_sigue_autorizado() -> None:
    """``#poloref105`` y ``#PoloRef105`` siguen valiendo con el nombre ``Polo Ref 105``."""
    for tag in ("#poloref105", "#PoloRef105", "#Poloref105"):
        assert _validate(Platform.INSTAGRAM, NEUTRAL, BANK_FACTS, (tag,)) == [], tag
        assert _validate(Platform.INSTAGRAM, NEUTRAL, NO_FACTS, (tag,)), tag


# --- condiciones autorizadas --------------------------------------------------------------------
def test_F05_sorteo_solo_con_condiciones_autorizadas() -> None:
    promo = PromotionFact(
        title="Sorteo de fin de año",
        authorized_conditions="Sorteo de una gorra bordada autorizado por Coljuegos",
        valid_from=NOW - timedelta(days=1),
        valid_to=PROMO_END,
    )
    text = f"{LEAD} Participa en el sorteo de una gorra bordada autorizado por Coljuegos."
    without = _validate(Platform.FACEBOOK, text, NO_FACTS)
    assert any("sorteo" in r for r in without), without
    with_promo = _validate(Platform.FACEBOOK, text, AuthorizedFacts(promotions=(promo,)))
    assert not any("sorteo" in r for r in with_promo), with_promo
    # Vencida la promoción, el sorteo deja de estar autorizado.
    later = CopyValidator(FixedClock(PROMO_END + timedelta(minutes=1)))
    report = later.validate(Platform.FACEBOOK, text, CTA, [], AuthorizedFacts(promotions=(promo,)))
    assert any("sorteo" in r for r in report.reasons)


def test_F05_raices_con_limite_de_palabra() -> None:
    """Las raíces solo cuentan al comienzo de una palabra y no tocan palabras del oficio."""
    validator = CopyValidator(FixedClock(NOW))
    for legit in (
        "Dotaciones para electricistas y técnicos de la empresa de energía.",
        "Bordado en el lado izquierdo del pecho, como pidió tu equipo.",
        "Uniformes para la alcaldía y la gobernación con escudo bordado.",
        "Camisetas para el devoto del buen bordado y los pivotes de la cancha.",
        "Cuéntanos tu idea y la convertimos en un bordado para tu campaña.",
    ):
        assert validator.check_blocklist(legit) == [], legit
    assert {r.split()[0] for r in DEFAULT_BLOCK_ROOTS} >= {"petris", "uribis", "vot"}


# --- falsos positivos ---------------------------------------------------------------------------
#: Textos legítimos con hashtags normales (descompuestos, no deben activar ninguna regla).
LEGIT_WITH_HASHTAGS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Bordamos el logo de tu empresa con hilos de alta calidad y acabados limpios.",
     ("#Bordados", "#Barranquilla", "#DotacionesEmpresariales")),
    ("Uniformes escolares con escudo bordado para colegios de toda la ciudad.",
     ("#UniformesEscolares", "#Bordados")),
    ("Camisetas en algodón con tu logo bordado. Pídelas por $45.000 la unidad.",
     ("#CamisetasBordadas", "#HechoEnColombia")),
    ("Delantales bordados para cocinas, cafeterías y panaderías de tu barrio.",
     ("#Delantales", "#Medellin", "#Emprendimiento")),
    ("Gorras bordadas para tu marca: una forma sencilla de que todos te recuerden.",
     ("#GorrasBordadas", "#PerchasColombia")),
    ("Dotaciones en drill para tu equipo de trabajo, cómodas para el día a día.",
     ("#DotacionIndustrial", "#Bogota", "#Cali")),
    ("Bordamos nombres, cargos y logos en camisas para tu negocio.",
     ("#BordadoPersonalizado", "#LogoBordado")),
    ("Mira el Polo Ref 105 en nuestro perfil @perchascolombia y elige tu color.",
     ("#PoloRef105", "#Bordados")),
    ("Nueva Camiseta Línea 2026 con bordado en el pecho, ideal para tu equipo.",
     ("#CamisetaLinea2026", "#ModaColombiana")),
    ("¡Llegó la Semana del Bordado! 20% de descuento en bordados personalizados.",
     ("#SemanaDelBordado", "#TallerDeBordado", "#Bordados")),
)  # fmt: skip


def test_F05_textos_legitimos_con_hashtags_pasan() -> None:
    for text, tags in LEGIT_WITH_HASHTAGS:
        for platform in PLATFORMS:
            assert _validate(platform, text, BANK_FACTS, tags) == [], (text, tags)
            assert _revalidate(platform, text, BANK_FACTS, tags)[0], (text, tags)


def test_F05_tasa_de_falsos_positivos_del_banco_ampliado() -> None:
    bank: list[tuple[str, tuple[str, ...]]] = [(t, ()) for t in LEGIT_BANK]
    bank += list(LEGIT_WITH_HASHTAGS)
    rejected: dict[str, list[str]] = {}
    for text, tags in bank:
        reasons: list[str] = []
        for platform in PLATFORMS:
            reasons += _validate(platform, text, BANK_FACTS, tags)
            ok, reason = _revalidate(platform, text, BANK_FACTS, tags)
            if not ok:
                reasons.append(reason)
        if reasons:
            rejected[text] = reasons
    rate = len(rejected) / len(bank)
    print(f"\nF-05 falsos positivos: {len(rejected)}/{len(bank)} = {rate:.1%}")
    assert len(bank) >= 77
    assert set(rejected) <= KNOWN_LEGACY_FALSE_POSITIVES, rejected
    assert rate <= 0.05


# --- linealidad ---------------------------------------------------------------------------------
UNITS = ["treintaicinco ", "quince lukas ", "en una hora ", "petrista ", "pe tris ta ",
         "#llegaManana ", "vale lukas ", "sorteo ", "ñapa ", "si no te gusta ",
         "a1B2 "]  # fmt: skip


@pytest.mark.parametrize("unit", UNITS)
def test_F05_reglas_nuevas_lineales_50000_caracteres(unit: str) -> None:
    from app.ai.structural import StructuralFacts

    sf = StructuralFacts.build(BANK_FACTS, NOW)
    validator = CopyValidator(FixedClock(NOW))

    def run(text: str) -> None:
        for pattern in (NUMBER_WORD_GLUED, NUMBER_WORD_UNIT):
            list(pattern.finditer(text))
        decompose_hashtag(text)
        check_structure(canonical(text), sf)
        validator.check_blocklist(text)

    assert_linear(run, unit, 0.2 * 5)  # cinco pasadas: 0,2 s por cada una
