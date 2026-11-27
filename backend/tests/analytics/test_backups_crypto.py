"""Cifrado y contenedor de respaldos (F9-01, F9-02: zip-slip imposible)."""

from __future__ import annotations

import base64
import json
import time

import pytest

from app.backups import container
from app.backups.crypto import (
    MAGIC,
    BackupCryptoError,
    decrypt,
    encrypt,
    normalize_passphrase,
)
from app.core.errors import ValidationAppError

PASS = "frase de paso larga y segura 2026"


def test_ida_y_vuelta_y_cada_cifrado_es_distinto() -> None:
    payload = b"contenido secreto " * 100
    first, second = encrypt(payload, PASS), encrypt(payload, PASS)
    assert first != second  # sal y nonce nuevos
    assert decrypt(first, PASS) == decrypt(second, PASS) == payload
    assert first.startswith(MAGIC)
    assert payload[:18] not in first  # nada en claro


def test_frase_incorrecta_falla_con_el_mismo_mensaje_que_un_archivo_alterado() -> None:
    blob = encrypt(b"datos", PASS)
    with pytest.raises(BackupCryptoError) as wrong:
        decrypt(blob, "otra frase de paso distinta")
    tampered = bytearray(blob)
    tampered[-1] ^= 1
    with pytest.raises(BackupCryptoError) as altered:
        decrypt(bytes(tampered), PASS)
    assert str(wrong.value) == str(altered.value)  # no se distingue a propósito


def test_cualquier_byte_alterado_invalida_el_archivo() -> None:
    blob = encrypt(b"x" * 64, PASS)
    positions = [0, 3, len(MAGIC) + 5, 40, len(blob) // 2, len(blob) - 17, len(blob) - 1]
    for pos in positions:
        mutated = bytearray(blob)
        mutated[pos] ^= 0x01
        with pytest.raises(BackupCryptoError):
            decrypt(bytes(mutated), PASS)
    with pytest.raises(BackupCryptoError):
        decrypt(blob[:-5], PASS)  # truncado
    with pytest.raises(BackupCryptoError):
        decrypt(blob + b"x", PASS)  # con sobrante
    with pytest.raises(BackupCryptoError):
        decrypt(b"", PASS)


def test_los_parametros_de_scrypt_del_archivo_estan_acotados() -> None:
    """Un archivo hostil no puede pedir gigas de memoria para colgar la app."""
    blob = encrypt(b"x", PASS)
    header_len = int.from_bytes(blob[len(MAGIC) : len(MAGIC) + 2], "big")
    start = len(MAGIC) + 2
    header = json.loads(blob[start : start + header_len])
    header["n"] = 2**24
    forged_header = json.dumps(header, separators=(",", ":"), sort_keys=True).encode()
    forged = (
        MAGIC + len(forged_header).to_bytes(2, "big") + forged_header + blob[start + header_len :]
    )
    began = time.monotonic()
    with pytest.raises(BackupCryptoError):
        decrypt(forged, PASS)
    assert time.monotonic() - began < 2  # se rechaza antes de derivar la clave
    header["n"], header["salt"] = 2**15, base64.b64encode(b"corta").decode()
    short = json.dumps(header, separators=(",", ":"), sort_keys=True).encode()
    with pytest.raises(BackupCryptoError):
        decrypt(MAGIC + len(short).to_bytes(2, "big") + short + blob[start + header_len :], PASS)


@pytest.mark.parametrize("weak", ["corta", "aaaaaaaaaaaaaaaa", "", "x" * 300])
def test_frases_debiles_se_rechazan(weak: str) -> None:
    with pytest.raises(ValidationAppError):
        normalize_passphrase(weak)
    with pytest.raises(ValidationAppError):
        encrypt(b"x", weak)


def test_la_frase_se_normaliza_unicode() -> None:
    composed = "contraseña de respaldo ñandú"
    decomposed = "contrasen\u0303a de respaldo n\u0303andu\u0301"
    assert decrypt(encrypt(b"ok", composed), decomposed) == b"ok"


# ----------------------------------------------------------------------- contenedor
def test_contenedor_ida_y_vuelta_y_huella() -> None:
    entries = {container.DB_ENTRY: b"SQLite format 3\x00base", container.SETTINGS_ENTRY: b"{}"}
    manifest, out = container.unpack(container.pack(entries, {"app_version": "x"}))
    assert out == entries and manifest["formato"] == 1
    assert {e["nombre"] for e in manifest["entradas"]} == set(entries)


def test_una_huella_que_no_coincide_se_detecta() -> None:
    payload = bytearray(container.pack({container.DB_ENTRY: b"abcdef"}, {}))
    payload[-1] ^= 0xFF  # cambia el contenido, el manifiesto conserva la huella vieja
    with pytest.raises(container.BackupFormatError, match="SHA-256"):
        container.unpack(bytes(payload))


def _forged(name: str, size: int = 3, extra: bytes = b"") -> bytes:
    body = b"abc"
    manifest = {
        "formato": 1,
        "entradas": [{"nombre": name, "tamano": size, "sha256": container.sha256_hex(body)}],
    }
    raw = json.dumps(manifest).encode()
    return container.PAYLOAD_MAGIC + len(raw).to_bytes(4, "big") + raw + body + extra


@pytest.mark.parametrize(
    "name",
    ["../../evil.txt", "..\\..\\Windows\\evil.dll", "/etc/passwd", "C:\\x.sqlite", "otro.bin"],
)
def test_zip_slip_imposible_solo_hay_dos_entradas_de_nombre_fijo(name: str) -> None:
    with pytest.raises(container.BackupFormatError):
        container.unpack(_forged(name))
    with pytest.raises(container.BackupFormatError):
        container.pack({name: b"x", container.DB_ENTRY: b"y"}, {})


def test_contenedor_rechaza_sobrantes_incompletos_y_duplicados() -> None:
    with pytest.raises(container.BackupFormatError):
        container.unpack(_forged(container.DB_ENTRY, extra=b"EXTRA"))
    with pytest.raises(container.BackupFormatError):
        container.unpack(_forged(container.DB_ENTRY, size=999))
    with pytest.raises(container.BackupFormatError):
        container.unpack(b"no es un respaldo")
    with pytest.raises(container.BackupFormatError):
        container.unpack(_forged(container.SETTINGS_ENTRY))  # sin base de datos
    manifest = {
        "formato": 1,
        "entradas": [
            {"nombre": container.DB_ENTRY, "tamano": 1, "sha256": container.sha256_hex(b"a")}
        ]
        * 2,
    }
    raw = json.dumps(manifest).encode()
    dup = container.PAYLOAD_MAGIC + len(raw).to_bytes(4, "big") + raw + b"aa"
    with pytest.raises(container.BackupFormatError):
        container.unpack(dup)
