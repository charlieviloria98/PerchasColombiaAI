from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from app.core.config import HOST, Settings


def test_host_fijo(settings: Settings) -> None:
    assert settings.host == "127.0.0.1" == HOST


def test_host_no_configurable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PERCHAS_HOST", "0.0.0.0")
    assert Settings(data_dir=tmp_path).host == "127.0.0.1"
    assert Settings(data_dir=tmp_path, host="0.0.0.0").host == "127.0.0.1"  # type: ignore[call-arg]
    with pytest.raises(AttributeError):
        Settings(data_dir=tmp_path).host = "0.0.0.0"  # type: ignore[misc]


def test_puerto_configurable_y_validado(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PERCHAS_PORT", "9000")
    s = Settings(data_dir=tmp_path)
    assert s.port == 9000
    assert s.allowed_hosts == {"127.0.0.1:9000", "localhost:9000"}
    with pytest.raises(ValidationError):
        Settings(data_dir=tmp_path, port=80)


def test_valores_por_defecto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PERCHAS_PORT", raising=False)
    monkeypatch.delenv("PERCHAS_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", "C:/Datos")
    s = Settings()
    assert s.port == 8765
    assert s.timezone == "America/Bogota"
    assert s.data_dir == Path("C:/Datos") / "PerchasColombiaAI"
    assert s.db_path == s.data_dir / "data" / "perchas.db"


def test_ensure_dirs(settings: Settings) -> None:
    settings.ensure_dirs()
    for name in ("data", "tmp", "logs", "backups"):
        assert (settings.data_dir / name).is_dir()


def test_el_servidor_solo_escucha_en_loopback(settings: Settings) -> None:
    # F1-06: ahora el socket se crea aparte (SO_EXCLUSIVEADDRUSE) y se pasa a uvicorn.Server.
    from app import main
    from app.core.acl import AclReport

    with (
        patch.object(main.uvicorn, "Server") as server_cls,
        patch.object(main, "get_settings", return_value=settings),
        patch.object(main, "bind_exclusive_socket") as bind,
        patch.object(main, "check_directory_acl", return_value=AclReport()),
        patch.object(main, "ensure_secure_keyring_backend"),
        patch.object(main, "KeyringSecretStore"),
    ):
        main.run()
    bind.assert_called_once_with("127.0.0.1", settings.port)
    config = server_cls.call_args.args[0]
    assert config.host == "127.0.0.1"
    assert config.port == settings.port
    assert config.access_log is False
    assert config.proxy_headers is False
    server_cls.return_value.run.assert_called_once_with(sockets=[bind.return_value])
