from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.logging import redact_text, redact_value, setup_logging, teardown_logging

# Valores sintéticos armados por partes (B-08): el archivo no contiene secretos literales.
SECRETS = [
    "sk-" + "ant-" + "api03-AbCdEf123456_xyz-0987654321",
    "sk-" + "proj-AbCdEf1234567890abcdef",
    "EA" + "AGm0PX4ZCps" + "BAKZCtestTOKEN" + "value1234567890",
    "ya" + "29." + "a0AfH6SMBx-secretGoogleToken_123",
    "1" + "//" + "0gAbCdEfGhIjKl" + "MnOpQrStUvWxYz-refresh",
]


@pytest.mark.parametrize("secret", SECRETS)
def test_redact_text_patrones(secret: str) -> None:
    out = redact_text(f"usando clave {secret} en la llamada")
    assert secret not in out
    assert "[REDACTED]" in out


def test_redact_bearer_y_clave_valor() -> None:
    assert "abc123" not in redact_text("Authorization: Bearer abc123.def")
    assert "hunter2" not in redact_text("password=hunter2&x=1")
    assert "zzz" not in redact_text('{"refresh_token": "zzz"}')
    assert redact_text("mensaje normal sin secretos") == "mensaje normal sin secretos"


def test_redact_value_dicts_anidados() -> None:
    data = {
        "user": "ana",
        "token": "abc",
        "nested": {"api_key": "k", "Password": "p", "list": [{"client_secret": "s"}, "ok"]},
        "n": 3,
    }
    out = redact_value(data)
    assert out["user"] == "ana"
    assert out["n"] == 3
    assert out["token"] == "[REDACTED]"
    assert out["nested"]["api_key"] == "[REDACTED]"
    assert out["nested"]["Password"] == "[REDACTED]"
    assert out["nested"]["list"][0]["client_secret"] == "[REDACTED]"
    assert out["nested"]["list"][1] == "ok"


@pytest.fixture
def log_file(tmp_path: Path) -> Iterator[Path]:
    setup_logging(tmp_path / "logs")
    yield tmp_path / "logs" / "perchas.log"
    teardown_logging()


def _lines(path: Path) -> list[dict[str, object]]:
    for handler in logging.getLogger().handlers:
        handler.flush()
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_logger_json_redacta_secretos(log_file: Path) -> None:
    log = logging.getLogger("prueba")
    log.warning("clave %s usada", SECRETS[0])
    log.info(
        "extra", extra={"token": "valor-suelto-1", "detalle": {"password": "x"}, "ok": "visible"}
    )
    log.info("header Bearer eyJhbGciOi.payload.firma")
    try:
        raise ValueError(f"falló con {SECRETS[3]}")
    except ValueError:
        log.exception("error")
    content = log_file.read_text(encoding="utf-8")
    for secret in [*SECRETS, "eyJhbGciOi", "valor-suelto-1"]:
        assert secret not in content
    records = _lines(log_file)
    assert records[0]["level"] == "WARNING"
    assert records[1]["token"] == "[REDACTED]"
    assert records[1]["ok"] == "visible"
    assert "ya29" not in str(records[3]["exception"])
    assert all("ts" in r for r in records)


def test_setup_logging_idempotente(tmp_path: Path) -> None:
    before = len(logging.getLogger().handlers)
    setup_logging(tmp_path / "a")
    setup_logging(tmp_path / "a")
    assert len(logging.getLogger().handlers) == before + 1
    teardown_logging()
    assert len(logging.getLogger().handlers) == before
