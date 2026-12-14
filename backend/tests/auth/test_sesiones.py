"""Sesiones con identidad (login multicliente): compatibilidad y revocaciones."""

from __future__ import annotations

from app.core.session import EMERGENCY_IDENTITY, ROLE_ADMIN, ROLE_CLIENT, Identity, SessionStore
from app.models.accounts import CLIENTE_PERCHAS_ID

ADMIN = Identity(user_id=1, correo="admin@example.com", nombre="Admin", rol=ROLE_ADMIN)
CLIENTE = Identity(
    user_id=2, correo="cliente@example.com", nombre=None, rol=ROLE_CLIENT, cliente_id=7
)


def _store() -> SessionStore:
    return SessionStore("clave-csrf-de-prueba-para-sesiones-1234567890")


def test_create_sin_argumentos_es_acceso_de_emergencia_viendo_perchas() -> None:
    store = _store()
    sid = store.create()
    assert store.validate(sid)
    assert store.identity_of(sid) == (EMERGENCY_IDENTITY, CLIENTE_PERCHAS_ID)


def test_un_cliente_siempre_ve_su_propio_cliente() -> None:
    store = _store()
    sid = store.create(CLIENTE, active_client_id=CLIENTE_PERCHAS_ID)
    assert store.identity_of(sid) == (CLIENTE, 7)
    assert store.set_active_client(sid, CLIENTE_PERCHAS_ID) is False
    assert store.identity_of(sid) == (CLIENTE, 7)


def test_tras_restaurar_se_cierran_las_sesiones_de_usuarios_no_habilitados() -> None:
    store = _store()
    admin = store.create(ADMIN)
    cliente = store.create(CLIENTE)
    emergencia = store.create()
    assert store.revoke_users_except({1}) == 1
    assert store.validate(admin)
    assert not store.validate(cliente)
    assert store.validate(emergencia)
