from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.core.clock import FixedClock, SystemClock, to_local
from app.core.secrets import SERVICE_NAME, InMemorySecretStore, KeyringSecretStore, SecretStore


def test_inmemory_ciclo_completo() -> None:
    store: SecretStore = InMemorySecretStore()
    assert store.get("a") is None
    assert not store.exists("a")
    store.set("a", "valor")
    assert store.get("a") == "valor"
    assert store.exists("a")
    store.set("a", "nuevo")
    assert store.get("a") == "nuevo"
    store.delete("a")
    assert not store.exists("a")
    store.delete("a")  # borrar inexistente no falla


def test_inmemory_no_filtra_en_repr() -> None:
    store = InMemorySecretStore()
    store.set("k", "supersecreto")
    assert "supersecreto" not in repr(store)


def test_nombre_vacio_rechazado() -> None:
    with pytest.raises(ValueError, match="vacío"):
        InMemorySecretStore().set(" ", "x")


def test_keyring_store_usa_el_servicio_correcto(monkeypatch: pytest.MonkeyPatch) -> None:
    import keyring

    calls: dict[str, str] = {}
    monkeypatch.setattr(keyring, "set_password", lambda s, n, v: calls.update({f"{s}/{n}": v}))
    monkeypatch.setattr(keyring, "get_password", lambda s, n: calls.get(f"{s}/{n}"))
    store = KeyringSecretStore(backend_check=lambda: None)
    store.set("meta", "tok")
    assert calls == {f"{SERVICE_NAME}/meta": "tok"}
    assert SERVICE_NAME == "PerchasColombiaAI"
    assert store.exists("meta")
    assert not store.exists("otro")


def test_keyring_delete_inexistente_no_falla(monkeypatch: pytest.MonkeyPatch) -> None:
    import keyring
    from keyring.errors import PasswordDeleteError

    def _raise(service: str, name: str) -> None:
        raise PasswordDeleteError("no existe")

    monkeypatch.setattr(keyring, "delete_password", _raise)
    KeyringSecretStore(backend_check=lambda: None).delete("nada")


def test_fixed_clock() -> None:
    clock = FixedClock(datetime(2027, 1, 1, 12, tzinfo=UTC))
    assert clock.now() == datetime(2027, 1, 1, 12, tzinfo=UTC)
    clock.advance(timedelta(hours=1))
    assert clock.now().hour == 13
    assert to_local(clock.now()).hour == 8  # Bogotá = UTC-5


def test_fixed_clock_exige_zona() -> None:
    with pytest.raises(ValueError, match="zona horaria"):
        FixedClock(datetime(2027, 1, 1))


def test_system_clock_es_utc() -> None:
    assert SystemClock().now().utcoffset() == timedelta(0)
