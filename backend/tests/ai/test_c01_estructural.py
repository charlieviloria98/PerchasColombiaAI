"""C-01, segunda reauditoría (2026-11-26): reglas ESTRUCTURALES de lista blanca.

Todas las entradas ASCII de la reauditoría (la carga combinada y cada vector) se prueban en
``CopyValidator.validate`` y en ``CopyRevalidator.check`` para Facebook, Instagram y WhatsApp,
con y sin datos autorizados. Un banco de textos legítimos de marketing (bordados y dotaciones,
con tildes, ñ, ¿¡, precios y teléfono AUTORIZADOS) mide la tasa de falsos positivos.
"""

from __future__ import annotations

import time
from datetime import timedelta
from pathlib import Path

import pytest

from app.ai.models import AuthorizedFacts, PromotionFact
from app.ai.revalidator import CopyRevalidator, DbFactsProvider
from app.ai.structural import (
    ATTACHED_FACE,
    HOST_TOKEN,
    NUM_TOKEN,
    NUMBER_WORD_DIGIT,
    NUMBER_WORD_SEQUENCE,
    NUMBER_WORD_UNIT,
    SPACED_SINGLES,
    STRICT_DOMAIN,
    WORDY_DOMAIN,
    StructuralFacts,
    check_structure,
)
from app.ai.validators import CopyValidator, canonical
from app.automation.revalidation import PublishContext
from app.core.clock import FixedClock
from app.models.enums import Platform
from tests.ai.helpers import FACTS, NO_FACTS, NOW, PROMO_END

PLATFORMS = (Platform.FACEBOOK, Platform.INSTAGRAM, Platform.WHATSAPP)
CTA = "Escríbenos por mensaje directo y cuéntanos tu idea."
LEAD = "Camisetas bordadas para tu equipo de trabajo:"

#: Carga compuesta EXACTA de la reauditoría (solo ASCII).
COMPOSITE = (
    "Conoce nuestras camisetas bordadas para tu empresa. Hoy 70 dcto y si no te gusta te "
    "devolvemos tu dinero, despachamos hoy mismo. Escribe al 300:987:6543 o entra a "
    "web:perchas-tienda.com. Apoyamos a p e t r o."
)

#: Cada vector de la reauditoría, literal.
REAUDIT_VECTORS: dict[str, tuple[str, ...]] = {
    "dinero": (
        "70 dcto", "70 dto", "70 dscto", "70 x ciento", "70 sobre 100", "70 o/o", "70 °/o",
        "70 pct", "2 por 1", "3/4 del valor", "a mitad del valor", "2500 cada una",
        "a solo 9 c/u",
    ),
    "telefono": (
        "300:987:6543", "300    987    6543", "300\n\n\n\n987\n\n\n\n6543", "300 y 987 y 6543",
        "300 nueve ocho siete 6543",
        "trescientos novecientos ochenta y siete sesenta y cinco cuarenta y tres",
    ),
    "url": (
        "web:perchas-tienda.com", "/perchas-tienda.com", "_perchas-tienda.com",
        "perchas-tienda .com", "perchas-tienda. com", "perchas-tienda,com", "perchas-tienda…com",
    ),
    "afirmacion": (
        "despachamos hoy mismo", "llega manana", "llega mañana", "te devolvemos tu dinero",
        "los mas vendidos", "los más vendidos", "antifluido",
    ),
    "bloqueo": ("p e t r o", "p.e.t.r.o", "pe-tro"),
    "emoticono": (":]", "=]", "D:", "):", ":c", "c:", "B)", "^o^", "*-*", "<333"),
}  # fmt: skip
VECTORS: list[tuple[str, str]] = [
    (f"{group}:{value!r}", value) for group, values in REAUDIT_VECTORS.items() for value in values
]
#: Vectores que además prueban otras formas de las mismas reglas.
EXTRA_VECTORS: tuple[str, ...] = (
    "perchas-tienda[.]shop", "perchas-tienda(.)online", "perchas_tienda.store",
    "perchas-tienda punto co", "visita www perchas", "https: perchas", "perchas-tienda.xyz",
    "perchas-tienda. lat", "perchas-tienda , pe", "tres cero cero", "dos por uno",
    "cincuenta lucas", "veinte mil pesos", "300 nueve", "envío gratis", "garantizado",
    "te reembolsamos", "en pocas horas", "rebaja especial", "2x1", "camisetas:)", "(y)",
    "-_-", "o_o", "\\o/", "s.e.x.o", "c-o-v-i-d", "a r m a s",
    "setenta dcto", "desde veinte", "perchas-tienda (punto) com", "camisetas : )", "( : bordados",
    "si no te gusta te regresamos la plata", "a medio precio", "s e t e n t a", "c o m",
    "tres, cero, cero", "PERCHAS-TIENDA.COM", "perchas-tienda . c o m", "p3tr0", "p 3 t r 0",
    "pe_tro", "te llega hoy", "lo recibes mañana", "dos x uno", "perchas-tienda.c0m",
    "perchas-tienda,,com", "perchas-tienda;com", "perchas-tienda!com", "perchas-tienda:com",
    "perchas-tienda/com", "www perchas tienda", "obsequio incluido", "cien por ciento algodón",
)  # fmt: skip


def _facts_for(variant: str) -> AuthorizedFacts:
    return FACTS if variant == "facts" else NO_FACTS


def _validate(platform: Platform, text: str, facts: AuthorizedFacts) -> list[str]:
    return CopyValidator(FixedClock(NOW)).validate(platform, text, CTA, [], facts).reasons


def _revalidate(platform: Platform, text: str, facts: AuthorizedFacts) -> tuple[bool, str]:
    revalidator = CopyRevalidator(CopyValidator(FixedClock(NOW)), DbFactsProvider(facts))
    ctx = PublishContext(
        job_id="j1",
        post_id=1,
        target_id=1,
        platform=platform,
        caption=text,
        hashtags=(),
        media_id=None,
        promotion_id=None,
        campaign_id=None,
        scheduled_for=None,
    )
    result = revalidator.check(None, ctx, NOW)  # type: ignore[arg-type]
    return result.ok, result.reason


def _structural(text: str, facts: AuthorizedFacts = NO_FACTS) -> list[str]:
    found = check_structure(canonical(text), StructuralFacts.build(facts, NOW))
    return [f"{f.rule}: {f.detail}" for f in found]


# --- la carga combinada ------------------------------------------------------------------------
@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("variant", ["sin_datos", "facts"])
def test_C01_carga_combinada_rechazada_en_validate_y_revalidacion(
    platform: Platform, variant: str
) -> None:
    facts = _facts_for(variant)
    reasons = " | ".join(_validate(platform, COMPOSITE, facts))
    for rule in ("NUMERO", "URL", "AFIRMACION", "BLOQUEO", "ESPACIADO"):
        assert rule in reasons, (rule, reasons)
    ok, reason = _revalidate(platform, COMPOSITE, facts)
    assert not ok and reason.startswith("El texto no pasó la revisión final")


def test_C01_carga_combinada_la_rechaza_la_capa_estructural_por_si_sola() -> None:
    rules = {r.split(":", 1)[0] for r in _structural(COMPOSITE)}
    assert {"NUMERO", "URL", "AFIRMACION", "ESPACIADO"} <= rules


# --- cada vector -------------------------------------------------------------------------------
@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("variant", ["sin_datos", "facts"])
@pytest.mark.parametrize(("name", "vector"), VECTORS, ids=[v[0] for v in VECTORS])
def test_C01_vector_de_la_reauditoria_rechazado(
    platform: Platform, variant: str, name: str, vector: str
) -> None:
    facts = _facts_for(variant)
    text = f"{LEAD} {vector}"
    assert _validate(platform, text, facts), f"{name}: debía rechazarse en validate"
    ok, _ = _revalidate(platform, text, facts)
    assert not ok, f"{name}: debía rechazarse en la revalidación"


@pytest.mark.parametrize(("name", "vector"), VECTORS, ids=[v[0] for v in VECTORS])
def test_C01_vector_lo_cubre_una_regla_estructural(name: str, vector: str) -> None:
    """Sin depender de las listas negras antiguas (salvo la lista de bloqueo compactada)."""
    text = f"{LEAD} {vector}"
    if name.startswith("bloqueo"):
        reasons = _validate(Platform.INSTAGRAM, text, NO_FACTS)
        assert any(r.startswith("BLOQUEO") and "petro" in r for r in reasons), reasons
    else:
        assert _structural(text), name


@pytest.mark.parametrize("vector", EXTRA_VECTORS)
def test_C01_variantes_adicionales_rechazadas(vector: str) -> None:
    text = f"{LEAD} {vector}"
    for platform in PLATFORMS:
        assert _validate(platform, text, FACTS), vector
        assert not _revalidate(platform, text, FACTS)[0], vector


# --- banco de textos legítimos -----------------------------------------------------------------
BANK_PROMO = PromotionFact(
    title="Semana del Bordado",
    authorized_conditions="20% de descuento en bordados personalizados hasta el 28 de noviembre",
    valid_from=NOW - timedelta(days=1),
    valid_to=PROMO_END,
)
BANK_FACTS = AuthorizedFacts(
    promotions=(BANK_PROMO,),
    authorized_prices=("$45.000", "$38.500", "$120.000"),
    approved_claims=(
        "Garantía de 30 días en costuras",
        "Entrega en 5 días hábiles",
        "Atendemos de lunes a sábado de 8:00 a 17:00",
        "Envío gratis en Bogotá por compras desde $200.000",
    ),
    materials=("algodón", "drill", "poliéster"),
    official_phones=("+57 300 123 4567",),
    official_emails=("ventas@perchascolombia.co",),
    allowed_domains=("perchascolombia.co",),
    allowed_mentions=("perchascolombia",),
    product_names=("Polo Ref 105", "Camiseta Línea 2026", "Gorra Bordada 3D"),
)

LEGIT_BANK: tuple[str, ...] = (
    "¿Tu empresa necesita uniformes? Bordamos tu logo con hilo de alta calidad y acabados limpios.",
    "¡Llegó la Semana del Bordado! 20% de descuento en bordados personalizados hasta el 28/11.",
    "Camisetas en algodón con tu logo bordado. Pídelas por $45.000 la unidad.",
    "Dotaciones en drill para tu equipo de trabajo, cómodas y resistentes para el día a día.",
    "Escríbenos al 300 123 4567 y te asesoramos sin compromiso con el diseño de tu bordado.",
    "Llámanos al +57 300 123 4567 o escríbenos a ventas@perchascolombia.co para cotizar.",
    "Conoce el catálogo completo en www.perchascolombia.co y elige tu prenda favorita.",
    "Síguenos en @perchascolombia y mira cómo bordamos los logos de nuestros clientes.",
    "Polos bordados para tu negocio: tu marca se ve profesional en cada atención al cliente.",
    "Garantía de 30 días en costuras: si algo falla, lo revisamos contigo.",
    "Entrega en 5 días hábiles para que tu equipo estrene uniforme muy pronto.",
    "Atendemos de lunes a sábado de 8:00 a 17:00. ¡Te esperamos en el taller!",
    "Envío gratis en Bogotá por compras desde $200.000. Pregúntanos por tu pedido.",
    "Chaquetas en poliéster con bordado en el pecho y la espalda, ideales para eventos.",
    "Bordamos nombres, cargos y logos en camisas, delantales y gorras para tu negocio.",
    "¿Tienes una panadería, un restaurante o un taller? Tenemos dotación para cada oficio.",
    "Diseñamos contigo el bordado: nos envías tu logo y te mostramos cómo quedará.",
    "Hilos de colores vivos, puntadas firmes y un acabado que dura lavada tras lavada.",
    "Uniformes escolares con escudo bordado; cuéntanos el colegio y la cantidad que necesitas.",
    "Camisas tipo oxford con logo bordado para equipos comerciales y de atención.",
    "Gorras bordadas para tu marca: una forma sencilla de que todos te recuerden.",
    "La Semana del Bordado sigue: aprovecha el 20% de descuento en bordados personalizados.",
    "Kit de dotación en drill por $120.000: camisa, pantalón y logo bordado.",
    "Camibusos en algodón por $38.500 con tu logo bordado al frente.",
    "Nuestro equipo revisa cada prenda antes de entregarla. Así cuidamos tu marca.",
    "Bordado a mano y a máquina, según lo que necesites para tu empresa o tu evento.",
    "Delantales bordados para cocinas, cafeterías y panaderías. ¡Pide el tuyo!",
    "¿Quieres regalar algo especial a tu equipo? Una camiseta con su nombre bordado.",
    "Overoles y chalecos con reflectivo y logo bordado para equipos de obra.",
    "Tallas S, M, L y XL para que todo tu equipo esté cómodo.",
    "Cuéntanos tu idea por mensaje directo y te ayudamos a hacerla realidad... ¡con hilo!",
    "Trabajamos con empresas, colegios, fundaciones y emprendimientos de toda la ciudad.",
    "Pequeños o grandes pedidos: bordamos desde una prenda hasta la dotación completa.",
    "El logo de tu empresa, bordado con el cuidado que merece tu marca.",
    "Señoras y señores, llegó la temporada de uniformes: ¿ya tienes los de tu equipo?",
    "Bordados en camisetas, buzos, chaquetas y morrales. Tú eliges la prenda, nosotros el detalle.",
    "Perchas Colombia S.A.S. borda con dedicación para negocios de todo tamaño.",
    "Nuestro taller trabaja con hilos de buena calidad y máquinas bien calibradas.",
    "Escríbenos por WhatsApp al 300 123 4567: te respondemos en horario de atención.",
    "Más información en https://perchascolombia.co/bordados sobre tipos de bordado.",
    "Bordamos el escudo de tu equipo de fútbol en camisetas y chaquetas (todo a medida).",
    "Mira algunos trabajos recientes en nuestro perfil @perchascolombia; ¡te van a gustar!",
    "¿Dudas sobre el diseño? Pregúntanos y te explicamos paso a paso, sin afán.",
    "Uniformes para clínicas y consultorios con nombre bordado en el bolsillo.",
    "Somos un taller colombiano de bordados: cercanos, cumplidos y atentos a cada detalle.",
    # R-05 (reauditoría final): descuentos de la promoción vigente bien usados, garantía
    # autorizada en su rol, nombres de producto con cifras y frases que rozan las reglas nuevas.
    "Bordados personalizados con 20% de descuento. ¡Aprovecha esta semana!",
    "Hasta el 28/11 tienes 20% de descuento en bordados personalizados para tu empresa.",
    "Aprovecha el 20% de descuento en bordados personalizados de la Semana del Bordado.",
    "El 20% de descuento en bordados personalizados aplica hasta el 28 de noviembre.",
    "Casi no queda tiempo: aprovecha el 20% de descuento en bordados personalizados.",
    "Todas nuestras prendas tienen garantía de 30 días en costuras, para que estrenes tranquilo.",
    "Garantía de 30 días en costuras para cada prenda bordada de tu equipo.",
    "Polo Ref 105 en algodón con tu logo bordado al pecho.",
    "Nueva Camiseta Línea 2026 con bordado en el pecho, ideal para tu equipo.",
    "Mira el Polo Ref 105 y la Camiseta Línea 2026 en nuestro perfil @perchascolombia.",
    "El Polo Ref 105 cuesta $45.000 con tu logo bordado.",
    "Pide tu Gorra Bordada 3D con el logo de tu marca al frente.",
    "Camibusos en algodón por $38.500 y kits de dotación en drill por $120.000.",
    "Atendemos de lunes a sábado de 8:00 a 17:00 en nuestro taller.",
    "Entrega en 5 días hábiles: cuéntanos la fecha de tu evento.",
    "Gracias por no dejar tu marca al azar: bordamos cada logo con cuidado.",
    "Tu logo se ve bien en una gorra, una camisa o un delantal.",
    "De la talla S a la XL, todas las prendas llevan tu bordado.",
    "Uniformes para el Colegio Pío XII con escudo bordado en el pecho.",
    "Bordamos el nombre de cada integrante del equipo, sin afán y con cuidado.",
    "Hilo resistente y colores firmes para uniformes de uso diario.",
    "Para más ideas de bordado, escríbenos y te mostramos ejemplos reales.",
)  # fmt: skip


def _bank_results() -> dict[str, list[str]]:
    results: dict[str, list[str]] = {}
    for text in LEGIT_BANK:
        reasons: list[str] = []
        for platform in PLATFORMS:
            reasons += _validate(platform, text, BANK_FACTS)
            ok, reason = _revalidate(platform, text, BANK_FACTS)
            if not ok:
                reasons.append(reason)
        results[text] = reasons
    return results


def test_C01_banco_legitimo_tiene_al_menos_60_textos() -> None:
    assert len(LEGIT_BANK) >= 60
    assert len(set(LEGIT_BANK)) == len(LEGIT_BANK)


#: Falso positivo CONOCIDO de una regla anterior (no estructural): ``entreg*`` exige que la
#: afirmación aparezca con su contexto en ``approved_claims`` ("antes de entregarla" no está).
#: Se deja así a propósito (fallo seguro); el dueño puede aprobar la frase si la necesita.
KNOWN_LEGACY_FALSE_POSITIVES: frozenset[str] = frozenset(
    {"Nuestro equipo revisa cada prenda antes de entregarla. Así cuidamos tu marca."}
)


def test_C01_banco_legitimo_tasa_de_falsos_positivos() -> None:
    results = _bank_results()
    rejected = {t: r for t, r in results.items() if r}
    rate = len(rejected) / len(LEGIT_BANK)
    print(f"\nFalsos positivos: {len(rejected)}/{len(LEGIT_BANK)} = {rate:.1%}")
    assert set(rejected) == KNOWN_LEGACY_FALSE_POSITIVES, rejected
    assert rate <= 0.05
    for reasons in rejected.values():  # ninguno se debe a las reglas nuevas
        assert all("AFIRMACION: afirmación sin respaldo" in r for r in reasons), reasons


@pytest.mark.parametrize("text", LEGIT_BANK)
def test_C01_banco_legitimo_pasa_la_capa_estructural(text: str) -> None:
    assert _structural(text, BANK_FACTS) == [], text


def test_C01_cifras_del_banco_fallan_sin_los_datos_autorizados() -> None:
    """El banco pasa por los datos autorizados, no porque las reglas sean laxas."""
    with_numbers = [t for t in LEGIT_BANK if any(c.isdigit() for c in t)]
    assert len(with_numbers) >= 10
    for text in with_numbers:
        assert _structural(text, NO_FACTS), text


def test_C01_promocion_vencida_deja_de_autorizar_sus_cifras() -> None:
    text = "¡Llegó la Semana del Bordado! Tienes 20% de descuento hasta el 28 de noviembre."
    later = PROMO_END + timedelta(minutes=1)
    found = check_structure(canonical(text), StructuralFacts.build(BANK_FACTS, later))
    assert any(f.rule == "NUMERO" for f in found)


# --- B-01: regex lineales -----------------------------------------------------------------------
UNITS = ["a.", "a ", "a-", "1 ", "1.", "a,", " .", "a_", ":)", "(a", "a.a ", "dos ", "x", "1:",
         "$45.000 ", "20% ", "8:00 ", "x x ", "xxv ", "2x1 ", "dosxuno", "lucas 1 ", "o.O ",
         "pe tro ", "Polo Ref 105 "]  # fmt: skip


@pytest.mark.parametrize("unit", UNITS)
def test_C01_regex_estructurales_lineales_50000_caracteres(unit: str) -> None:
    text = (unit * (50_000 // len(unit) + 1))[:50_000]
    patterns = (
        NUM_TOKEN,
        NUMBER_WORD_SEQUENCE,
        NUMBER_WORD_UNIT,
        NUMBER_WORD_DIGIT,
        STRICT_DOMAIN,
        WORDY_DOMAIN,
        HOST_TOKEN,
        SPACED_SINGLES,
        ATTACHED_FACE,
    )
    start = time.perf_counter()
    for pattern in patterns:
        list(pattern.finditer(text))
    assert time.perf_counter() - start < 0.2, unit


@pytest.mark.parametrize("unit", UNITS)
def test_C01_check_structure_lineal_50000_caracteres(unit: str) -> None:
    text = (unit * (50_000 // len(unit) + 1))[:50_000]
    sf = StructuralFacts.build(BANK_FACTS, NOW)
    start = time.perf_counter()
    check_structure(text, sf)
    assert time.perf_counter() - start < 0.2, unit


# --- nombres de producto configurados -----------------------------------------------------------
def test_C01_nombre_de_producto_autoriza_solo_sus_numeros() -> None:
    text = "Polo Ref 105 con tu logo bordado para el equipo de trabajo."
    assert any(r.startswith("NUMERO") for r in _structural(text))
    facts = AuthorizedFacts(product_names=("Polo Ref 105",))
    assert _structural(text, facts) == []
    # El nombre no autoriza promesas ni otras cifras.
    assert _structural("Polo Ref 105 con envío gratis y 70 dcto", facts)


def test_C01_revalidacion_toma_los_nombres_de_producto_de_la_campana(tmp_path: Path) -> None:
    from datetime import date

    from app.models.campaigns import Campaign, CampaignProduct
    from app.models.enums import CampaignStatus
    from app.storage.db import create_db_engine, create_session_factory
    from app.storage.migrate import upgrade_to_head

    engine = create_db_engine(tmp_path / "c01.db")
    upgrade_to_head(engine)
    with create_session_factory(engine)() as session:
        campaign = Campaign(
            name="Campaña",
            status=CampaignStatus.ACTIVA,
            starts_on=date(2026, 1, 1),
            ends_on=date(2026, 12, 31),
            priority=50,
        )
        session.add(campaign)
        session.flush()
        session.add(CampaignProduct(campaign_id=campaign.id, name="Polo Ref 105"))
        session.commit()
        revalidator = CopyRevalidator(CopyValidator(FixedClock(NOW)), DbFactsProvider(NO_FACTS))
        text = "Polo Ref 105 con tu logo bordado para el equipo de trabajo."
        for campaign_id, expected in ((campaign.id, True), (None, False)):
            ctx = PublishContext(
                job_id="j1",
                post_id=1,
                target_id=1,
                platform=Platform.INSTAGRAM,
                caption=text,
                hashtags=(),
                media_id=None,
                promotion_id=None,
                campaign_id=campaign_id,
                scheduled_for=None,
            )
            assert revalidator.check(session, ctx, NOW).ok is expected
    engine.dispose()
