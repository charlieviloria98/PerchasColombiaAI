"""redact_text debe ser lineal: entradas adversariales de 200 000 caracteres en < 1 s."""

from __future__ import annotations

import time

import pytest

from app.core.logging import REDACTED, redact_text

ADVERSARIAL = {
    "racha": "a" * 200_000,
    "palabra_clave_repetida": "token" * 40_000,
    "claves_sin_valor": "a=" * 100_000,
    "espacios": "a" + " " * 200_000,
    "palabras": "a " * 100_000,
    "comillas": 'x="' * 66_000,
    "clave_valor": "token=a " * 25_000,
}


@pytest.mark.parametrize("name", list(ADVERSARIAL))
def test_redact_text_es_lineal(name: str) -> None:
    started = time.monotonic()
    redact_text(ADVERSARIAL[name])
    assert time.monotonic() - started < 1.0


def test_redaccion_generica_conserva_el_comportamiento() -> None:
    assert redact_text("foo=token=abc") == f"foo=token={REDACTED}"
    assert redact_text('{"api_key": "zz yy"}') == f'{{"api_key": {REDACTED}}}'
    assert redact_text("password = hunter2 ok") == f"password = {REDACTED} ok"
    assert redact_text("modo=normal") == "modo=normal"
