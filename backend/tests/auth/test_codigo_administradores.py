"""El panel puede pedir el código para gestionar administradores (la API acepta la acción)."""

from __future__ import annotations

from typing import get_args

import pytest
from pydantic import ValidationError

from app.api.confirmation import ActionName, CodeRequestIn
from app.confirmation.service import ACTIONS


def test_la_api_acepta_la_accion_gestionar_administradores() -> None:
    assert "gestionar_administradores" in ACTIONS
    assert "gestionar_administradores" in get_args(ActionName)
    assert CodeRequestIn(accion="gestionar_administradores").accion == "gestionar_administradores"


def test_toda_accion_aceptada_por_la_api_existe_en_el_servicio() -> None:
    assert set(get_args(ActionName)) <= set(ACTIONS)
    with pytest.raises(ValidationError):
        CodeRequestIn.model_validate({"accion": "inventada"})
