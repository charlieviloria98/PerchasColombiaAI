from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.storage.db import create_db_engine, create_session_factory
from app.storage.migrate import upgrade_to_head

BASE_URL = "http://127.0.0.1:8765"


@pytest.fixture(autouse=True)
def _aislar_datos(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    r"""Garantiza que ninguna prueba toque %LOCALAPPDATA%\PerchasColombiaAI real."""
    monkeypatch.setenv("PERCHAS_DATA_DIR", str(tmp_path_factory.mktemp("aislado")))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path_factory.mktemp("localappdata")))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Ajustes con directorio de datos temporal (nunca la BD real)."""
    return Settings(data_dir=tmp_path / "datos", port=8765)


@pytest.fixture
def bootstrap_tokens() -> list[str]:
    """Captura el token de arranque que el backend entrega al lanzador."""
    return []


@pytest.fixture
def app(settings: Settings, bootstrap_tokens: list[str]) -> FastAPI:
    application = create_app(settings, bootstrap_sink=bootstrap_tokens.append)

    async def echo() -> dict[str, bool]:
        return {"ok": True}

    # Ruta de prueba para ejercitar Origin + CSRF con todos los métodos.
    application.add_api_route("/api/_test/echo", echo, methods=["POST", "PUT", "PATCH", "DELETE"])
    return application


@pytest.fixture
def anon_client(app: FastAPI) -> Iterator[TestClient]:
    """Cliente SIN sesión (no ha canjeado el token de arranque)."""
    with TestClient(app, base_url=BASE_URL) as test_client:
        yield test_client


@pytest.fixture
def client(anon_client: TestClient, bootstrap_tokens: list[str]) -> TestClient:
    """Cliente con sesión: canjea el token de arranque como lo hace el navegador."""
    response = anon_client.get(
        "/bootstrap", params={"t": bootstrap_tokens[0]}, follow_redirects=False
    )
    assert response.status_code == 303
    return anon_client


@pytest.fixture
def csrf_token(client: TestClient) -> str:
    token: str = client.get("/api/csrf").json()["csrf_token"]
    return token


@pytest.fixture
def db_engine(tmp_path: Path) -> Iterator[Engine]:
    engine = create_db_engine(tmp_path / "test.db")
    upgrade_to_head(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(db_engine: Engine) -> sessionmaker[Session]:
    return create_session_factory(db_engine)


@pytest.fixture
def session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    with session_factory() as db_session:
        yield db_session


@pytest.fixture
def csrf_headers(client: TestClient) -> dict[str, str]:
    """Cabeceras de una petición legítima del panel (Origin + CSRF ligado a la sesión)."""
    token: str = client.get("/api/csrf").json()["csrf_token"]
    return {"Origin": BASE_URL, "X-CSRF-Token": token, "Content-Type": "application/json"}


@pytest.fixture(autouse=True)
def _limpiar_secretos_registrados() -> Iterator[None]:
    """Cada prueba empieza sin valores de secretos registrados en el redactor."""
    from app.core.logging import clear_registered_secrets

    clear_registered_secrets()
    yield
    clear_registered_secrets()
