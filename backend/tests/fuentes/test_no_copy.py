"""NoCopyGuard: original, usuario, nombres, frases de crédito, tildes y mayúsculas."""

from __future__ import annotations

from app.fuentes.no_copy import NoCopyGuard

GUARD = NoCopyGuard()
ORIGINAL = "Estrenando uniformes bordados para toda la familia con mucho cariño"


def test_texto_distinto_es_aceptado() -> None:
    assert GUARD.check("Bordamos tu logo con acabado profesional", ORIGINAL, ["ana.gomez"]) is None


def test_cinco_palabras_seguidas_del_original_se_rechazan() -> None:
    text = "Mira: UNIFORMES bordados para toda la familia, ¡ya!"
    assert GUARD.check(text, ORIGINAL, []) is not None


def test_cuatro_palabras_seguidas_no_bastan() -> None:
    assert GUARD.check("uniformes bordados para toda", ORIGINAL, []) is None


def test_tildes_y_mayusculas_no_eluden_la_comparacion() -> None:
    assert (
        GUARD.check(
            "ESTRÉNANDO uniformes bórdados para toda", "estrenando uniformes bordados para toda", []
        )
        is not None
    )


def test_usuario_nombre_y_permiso_se_rechazan() -> None:
    prohibited = ["ana.gomez", "Ana Gómez", "María Pérez"]
    assert GUARD.check("Gracias ana.gomez por la idea", "x", prohibited) is not None
    assert GUARD.check("Una idea de ANA GOMEZ", "x", prohibited) is not None
    assert GUARD.check("Gracias maría pérez", "x", prohibited) is not None


def test_arroba_y_frases_de_credito_se_rechazan() -> None:
    for text in (
        "Mira @alguien",
        "Vía nuestra clienta",
        "Créditos a la dueña",
        "cortesía de la familia",
        "Repost de una amiga",
        "regram",
        "Foto de la clienta",
    ):
        assert GUARD.check(text, "otra cosa", []) is not None, text


def test_palabra_corta_prohibida_no_coincide_dentro_de_otra() -> None:
    assert GUARD.check("Una banana amarilla", "x", ["ana"]) is None
