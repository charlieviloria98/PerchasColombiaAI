from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import ConflictError, NotFoundError


def test_errores_de_dominio_y_validacion(app: FastAPI, bootstrap_tokens: list[str]) -> None:
    async def no_existe() -> None:
        raise NotFoundError("La campaña no existe.")

    async def conflicto() -> None:
        raise ConflictError()

    async def con_param(n: int) -> int:
        return n

    app.add_api_route("/api/_test/nf", no_existe, methods=["GET"])
    app.add_api_route("/api/_test/cf", conflicto, methods=["GET"])
    app.add_api_route("/api/_test/val", con_param, methods=["GET"])
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        # Toda la API exige sesión: se canjea el token de arranque como el navegador.
        c.get("/bootstrap", params={"t": bootstrap_tokens[0]}, follow_redirects=False)
        nf = c.get("/api/_test/nf")
        assert nf.status_code == 404
        assert nf.json() == {"error": {"code": "no_encontrado", "message": "La campaña no existe."}}
        assert c.get("/api/_test/cf").status_code == 409
        val = c.get("/api/_test/val?n=abc")
        assert val.status_code == 422
        assert val.json()["error"]["code"] == "validacion"
        assert "n" in val.json()["error"]["message"]
        assert c.get("/api/health").request.method == "GET"
        assert c.post("/api/health", headers={"Origin": "http://127.0.0.1:8765"}).status_code == 403
