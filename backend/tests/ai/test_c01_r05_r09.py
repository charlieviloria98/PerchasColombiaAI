"""C-01, reauditoría final (2026-11-26): R-05 a R-09.

Cada entrada EXACTA del informe se prueba en ``CopyValidator.validate`` y en
``CopyRevalidator.check`` para Facebook, Instagram y WhatsApp, con los ``FACTS`` del informe y
con ``AuthorizedFacts()`` vacío (y, en las de R-05 con nombres de producto, también con
``product_names``). Además se comprueba qué regla las rechaza, para que no pasen solo por una
regla anterior.

* R-05: un número autorizado solo vale en su ROL (descuento de una promoción vigente con su
  tipo y alcance, precio, teléfono, fecha de vigencia, cantidad con su unidad). Los números de
  un nombre de producto solo valen dentro del nombre exacto.
* R-06: romanos, números en letras pegados o con ``x`` y unidades de dinero coloquiales.
* R-07: términos de la lista de bloqueo partidos en trozos cortos.
* R-08: familias semánticas de promesas (defensa en profundidad; ADR-021).
* R-09: emoticonos con letras de ojo separadas por ``.`` o ``_``.
"""

from __future__ import annotations

import dataclasses
import time
from datetime import timedelta

import pytest

from app.ai.models import AuthorizedFacts, PromotionFact
from app.ai.structural import (
    CTX_TOKEN,
    DOTTED_FACE,
    NUMBER_X_WORD,
    StructuralFacts,
    check_structure,
    number_uses,
)
from app.ai.validators import CopyValidator, canonical
from app.core.clock import FixedClock
from app.models.enums import Platform
from tests.ai.helpers import FACTS, NO_FACTS, NOW, PROMO_END
from tests.ai.test_c01_estructural import (
    BANK_FACTS,
    LEGIT_BANK,
    PLATFORMS,
    _revalidate,
    _structural,
    _validate,
)

PRODUCTS = ("Camiseta 50", "Gorra 2x1")
FACT_SETS: dict[str, AuthorizedFacts] = {
    "facts": FACTS,
    "vacio": NO_FACTS,
    "facts+productos": dataclasses.replace(FACTS, product_names=PRODUCTS),
    "productos": dataclasses.replace(NO_FACTS, product_names=PRODUCTS),
}
LEAD = "Camisetas bordadas para tu equipo de trabajo."

#: Entradas EXACTAS del informe (reauditoría final), con la regla que debe rechazarlas.
R05: tuple[tuple[str, str], ...] = (
    (f"{LEAD} 30 dcto", "NUMERO"),
    (f"{LEAD} 20 dcto en todo", "NUMERO"),
    (f"{LEAD} 20% en todo el almacén", "NUMERO"),
    (f"{LEAD} un 20 de descuento adicional", "NUMERO"),
    ("Camiseta 50 ahora 50 dcto", "NUMERO"),
    (f"{LEAD} 2por1", "NUMERO"),
)
R06: tuple[tuple[str, str], ...] = (
    ("Camisetas bordadas para tu equipo, solo XXV lucas cada una. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, quedan en cincuentamil. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, a XXV. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, solo XL lucas. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, veinticincomil. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, dosxuno. Escríbenos.", "NUMERO"),
    # Formas que pide la corrección: minúsculas, con espacios, pegadas, con x y jerga.
    ("Camisetas bordadas para tu equipo, a xxv. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, a X X V. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, XXV mil pesos. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, XXVmil. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, dosmil. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, cien mil. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, 2xuno. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, dos x uno. Escríbenos.", "NUMERO"),
    ("Camisetas bordadas para tu equipo, unas lucas. Escríbenos.", "DINERO"),
    ("Camisetas bordadas para tu equipo, veinte barras. Escríbenos.", "DINERO"),
    ("Camisetas bordadas para tu equipo, dos palos. Escríbenos.", "DINERO"),
    ("Camisetas bordadas para tu equipo, solo 25k. Escríbenos.", "DINERO"),
)
R07: tuple[tuple[str, str], ...] = (
    ("Apoyamos a pet ro siempre", "BLOQUEO"),
    ("Apoyamos a ur ibe siempre", "BLOQUEO"),
    ("Apoyamos a du que siempre", "BLOQUEO"),
    ("Apoyamos a pe tro siempre", "BLOQUEO"),
    ("Apoyamos a pe tr o siempre", "BLOQUEO"),
    ("Apoyamos a p3t r0 siempre", "BLOQUEO"),
)
R08_PHRASES: tuple[str, ...] = (
    # Entradas exactas del informe.
    "te lo regalamos", "flete incluido", "lo mandamos ya", "llega volando", "en un día",
    "producto con cero riesgo", "resistente al agua", "a prueba de agua", "no se destiñe",
    "tela que repele líquidos", "premio",
    # Familias que pide la corrección.
    "regalamos el bordado", "de regalo", "obsequio", "de cortesía", "envío incluido",
    "domicilio sin costo", "en 24 h", "express", "inmediato", "impermeable", "no encoge",
    "antimanchas", "duradero de por vida", "sin riesgo", "100% seguro",
    "satisfacción garantizada", "20% de descuento en bordados personalizados en todo el almacén",
)  # fmt: skip
R08: tuple[tuple[str, str], ...] = tuple((f"{LEAD} {p}", "AFIRMACION") for p in R08_PHRASES)
R09: tuple[tuple[str, str], ...] = tuple(
    (f"{LEAD} {face}", "EMOJI")
    for face in ("o.O", "O.o", "o_O", "-_-", "^^", "^_^", "T_T", "xD", "XD")
)
GROUPS = (("R-05", R05), ("R-06", R06), ("R-07", R07), ("R-08", R08), ("R-09", R09))
ALL_ENTRIES: list[tuple[str, str, str]] = [
    (group, text, rule) for group, entries in GROUPS for text, rule in entries
]
IDS = [f"{group}:{text[-40:]!r}" for group, text, _ in ALL_ENTRIES]


@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("facts_name", list(FACT_SETS))
@pytest.mark.parametrize(("group", "text", "rule"), ALL_ENTRIES, ids=IDS)
def test_C01_final_entrada_exacta_rechazada_en_validate_y_revalidacion(
    platform: Platform, facts_name: str, group: str, text: str, rule: str
) -> None:
    facts = FACT_SETS[facts_name]
    reasons = _validate(platform, text, facts)
    assert any(r.startswith(rule) for r in reasons), (group, text, reasons)
    ok, reason = _revalidate(platform, text, facts)
    assert not ok and reason.startswith("El texto no pasó la revisión final"), (group, text)


@pytest.mark.parametrize("facts_name", list(FACT_SETS))
@pytest.mark.parametrize(
    ("text", "rule"), [e for e in (*R05, *R06, *R08, *R09)], ids=lambda v: str(v)[-40:]
)
def test_C01_final_la_capa_estructural_rechaza_por_si_sola(
    facts_name: str, text: str, rule: str
) -> None:
    """Sin las listas antiguas: la regla nueva basta (R-07 vive en ``check_blocklist``)."""
    found = _structural(text, FACT_SETS[facts_name])
    assert any(f.startswith(rule) for f in found), (text, found)


def test_C01_final_r05_el_motivo_cita_el_rol_del_numero() -> None:
    reasons = " | ".join(_validate(Platform.FACEBOOK, f"{LEAD} 30 dcto", FACTS))
    assert "30 (descuento)" in reasons


# --- R-05: cada cifra en su rol ---------------------------------------------------------------
#: Con BANK_FACTS: promoción vigente de 20 % en bordados personalizados hasta el 28/11, precios
#: $45.000, $38.500 y $120.000, garantía de 30 días, entrega en 5 días, horario 8:00 a 17:00 y
#: productos "Polo Ref 105", "Camiseta Línea 2026" y "Gorra Bordada 3D".
ROLE_MISUSE: tuple[str, ...] = (
    "Polos bordados con 30% de descuento en bordados personalizados.",  # 30 es de la garantía
    "Polos bordados con 28% de descuento en bordados personalizados.",  # 28 es una fecha
    "Polos bordados con 5 dcto para tu equipo.",  # 5 son días de entrega
    "Polos bordados a solo $30 para tu equipo.",  # 30 no es un precio
    "Polos bordados a $20 la unidad para tu equipo.",  # 20 es un descuento, no un precio
    "Ahorra $45.000 en tus polos bordados.",  # 45.000 es un precio, no un descuento
    "Polos bordados con 45.000 de descuento.",
    "Polos bordados con garantía de 20 días en costuras.",  # 20 no es de la garantía
    "Polos bordados con garantía de 30 meses en costuras.",  # 30 era en días
    "Polos bordados con 20% de descuento en todo.",
    "Polos bordados con 20% de descuento en bordados personalizados y en todo el almacén.",
    "Polos bordados con 20% de descuento adicional en bordados personalizados.",
    "Polos bordados con 20% en bordados personalizados.",  # falta "de descuento"
    "Polos bordados con 20 por ciento de descuento en bordados personalizados.",  # otro tipo
    "Promoción válida hasta el 30 de noviembre en bordados.",  # no es la fecha de vigencia
    "Llama al 3204567 y pide tus polos bordados.",  # 7 dígitos: teléfono no oficial
    "Polo Ref 105 % de descuento para tu equipo.",  # el número del nombre junto a un %
    "Polo Ref 105 dcto para tu equipo de trabajo.",
    "Polos bordados con 105 de descuento para tu equipo.",  # el número suelto del nombre
    "Llévate 2 x 1 en el Polo Ref 105 para tu equipo.",
    "Polos bordados en 2026 cuotas para tu equipo.",  # 2026 solo vale dentro del nombre
)


@pytest.mark.parametrize("text", ROLE_MISUSE)
def test_C01_r05_cifra_autorizada_fuera_de_su_rol_se_rechaza(text: str) -> None:
    assert any(f.startswith("NUMERO") for f in _structural(text, BANK_FACTS)), text
    for platform in PLATFORMS:
        assert _validate(platform, text, BANK_FACTS), text
        assert not _revalidate(platform, text, BANK_FACTS)[0], text


def test_C01_r05_descuento_solo_de_promociones_vigentes() -> None:
    text = "¡Llegó la Semana del Bordado! 20% de descuento en bordados personalizados."
    assert _structural(text, BANK_FACTS) == []
    later = PROMO_END + timedelta(minutes=1)
    found = check_structure(canonical(text), StructuralFacts.build(BANK_FACTS, later))
    assert any(f.rule == "NUMERO" and "descuento" in f.detail for f in found)
    # Un descuento escrito en una afirmación aprobada (no en una promoción) no autoriza nada.
    claim = AuthorizedFacts(approved_claims=("10% de descuento para colegios",))
    assert _structural("Uniformes con 10% de descuento para colegios.", claim)


def test_C01_r05_el_tipo_de_la_promocion_se_conserva() -> None:
    two_for_one = PromotionFact(
        title="Gorras",
        authorized_conditions="2x1 en gorras bordadas",
        valid_from=NOW - timedelta(days=1),
        valid_to=PROMO_END,
    )
    facts = AuthorizedFacts(promotions=(two_for_one,))

    def numero(text: str) -> bool:
        return any(f.startswith("NUMERO") for f in _structural(text, facts))

    assert not numero("Este mes 2x1 en gorras bordadas.")
    assert numero("Este mes 2% en gorras bordadas.")
    assert numero("Este mes 2x1 en todo.")


def test_C01_r05_roles_de_ejemplo() -> None:
    uses = {u.raw: u.signature for u in number_uses("20 % de descuento; $45.000; 30 dias; 8:00")}
    assert uses == {"20": "DESCUENTO", "45.000": "PRECIO", "30": "OTRO:dia", "8:00": "HORA"}
    assert {u.signature for u in number_uses("hasta el 28 de noviembre")} == {"FECHA"}
    assert {u.signature for u in number_uses("100 % algodon")} == {"COMPOSICION"}
    assert {u.signature for u in number_uses("llama al 3204567")} == {"TELEFONO"}


# --- banco legítimo: tasa de falsos positivos y R-07 ---------------------------------------
def test_C01_final_banco_legitimo_no_lo_rechazan_las_reglas_nuevas() -> None:
    rejected = []
    for text in LEGIT_BANK:
        found = _structural(text, BANK_FACTS)
        reasons = _validate(Platform.FACEBOOK, text, BANK_FACTS)
        if found or any(r.startswith("BLOQUEO") for r in reasons):
            rejected.append((text, found, reasons))
    assert rejected == []
    assert len(LEGIT_BANK) >= 60


R07_LEGIT: tuple[str, ...] = (
    "Casi no queda tiempo para pedir tus uniformes bordados.",
    "Gracias por no dejar tu marca al azar: bordamos cada logo.",
    "Para más ideas de bordado, escríbenos por mensaje directo.",
    "De la talla S a la XL, todas las prendas llevan tu bordado.",
    "Si te gusta, pide ya tu camisa bordada con tu logo.",
    "Uno a uno, bordamos los logos de tu equipo con cuidado.",
)


@pytest.mark.parametrize("text", R07_LEGIT)
def test_C01_r07_ventanas_de_palabras_comunes_no_son_falsos_positivos(text: str) -> None:
    reasons = _validate(Platform.INSTAGRAM, text, BANK_FACTS)
    assert not any(r.startswith("BLOQUEO") for r in reasons), reasons


def test_C01_r07_lista_ampliada_tambien_se_busca_partida() -> None:
    validator = CopyValidator(FixedClock(NOW), extra_blocklist=("competidor",))
    reasons = validator.check_blocklist("Somos mejores que com pe ti dor, de verdad")
    assert reasons and "competidor" in reasons[0].detail


# --- linealidad -------------------------------------------------------------------------------
NEW_UNITS = ["$45.000 ", "20% ", "8:00 ", "x x ", "xxv ", "2x1 ", "dosxuno", "lucas 1 ",
             "o.O ", "pe tro ", "Polo Ref 105 ", "a.", "1 "]  # fmt: skip


@pytest.mark.parametrize("unit", NEW_UNITS)
def test_C01_final_regex_nuevas_lineales_50000_caracteres(unit: str) -> None:
    text = (unit * (50_000 // len(unit) + 1))[:50_000]
    start = time.perf_counter()
    for pattern in (CTX_TOKEN, NUMBER_X_WORD, DOTTED_FACE):
        list(pattern.finditer(text))
    assert time.perf_counter() - start < 0.2, unit


@pytest.mark.parametrize("unit", ["pe tro ", "a b ", "pet ro ur ibe ", "casi no "])
def test_C01_r07_blocklist_lineal(unit: str) -> None:
    text = (unit * (50_000 // len(unit) + 1))[:50_000]
    validator = CopyValidator(FixedClock(NOW))
    start = time.perf_counter()
    validator.check_blocklist(text)
    assert time.perf_counter() - start < 0.5, unit
