"""Pruebas del escáner de secretos del pre-commit (scripts/hooks/secret_scan.py)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "hooks" / "secret_scan.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("secret_scan_under_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # los dataclasses lo necesitan
    spec.loader.exec_module(module)
    return module


scan = _load()


def _kinds(text: str, path: str = "app/x.py") -> list[str]:
    return [f.kind for f in scan.scan_text(path, text)]


# Los "secretos" se construyen por partes para que este archivo no los contenga literales.
SK_ANT = "sk-" + "ant-" + "A1b2C3d4E5f6G7h8"
META = "EA" + "A" + "Bc9Xy2Qw7Lm4Np1Rt6Uv3Zk8"
GOOGLE = "ya" + "29." + "a0AfH6SMBxQ9_zLm-pK3"
REFRESH = "1" + "//" + "0gAbCdEfGhIjKlMnOpQrStUv"
AWS = "AK" + "IA" + "ABCDEFGHIJKLMNOP"
PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"
TIKTOK = "act" + ".Ab12Cd34Ef56Gh78Ij90Kl12"
RANDOM_VALUE = "Zx9" + "Qw7Lm2Pn5Rt8Vb3Kc6Hd4Jf"


@pytest.mark.parametrize(
    "secret", [SK_ANT, META, GOOGLE, REFRESH, AWS, PEM, TIKTOK, f"Bearer {RANDOM_VALUE}"]
)
def test_detecta_formatos_de_token(secret: str) -> None:
    assert _kinds(f'x = "{secret}"'), secret


def test_detecta_secreto_en_url() -> None:
    assert _kinds("https://graph.facebook.com/v1?access_token=" + RANDOM_VALUE)


def test_detecta_asignacion_sospechosa_por_entropia() -> None:
    kinds = _kinds("api_key = " + chr(34) + RANDOM_VALUE + chr(34))
    assert any("valor sospechoso" in k for k in kinds)


def test_detecta_cadena_larga_de_alta_entropia() -> None:
    blob = RANDOM_VALUE + "Gs0Ye9Wa8Uo7"
    assert "cadena de alta entropía" in _kinds(f"valor = {blob}")


@pytest.mark.parametrize(
    "line",
    [
        'password = "FAKE-contrasena-de-prueba"',
        'token = "changeme-ahora-mismo"',
        'api_key = "${API_KEY_DEL_ENTORNO}"',
        'secret = "<tu-secreto-aqui>"',
        'token: str = "aaaaaaaaaaaaaaaaaaaa"',  # entropía baja
        f'sha = "{"a1" * 32}"',  # hash hexadecimal
        "timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS_VALUE_X",
        "mensaje normal sin secretos de ningún tipo",
        'csrf_token = "x"',
        f"valor = {SK_ANT[:3]}FAKE-{SK_ANT[3:]}",  # convención FAKE-
    ],
)
def test_no_hay_falsos_positivos_comunes(line: str) -> None:
    assert _kinds(line) == []


def test_archivos_prohibidos_por_nombre() -> None:
    for name in (
        ".env",
        ".env.local",
        "claves.pem",
        "id.key",
        "perchas.db",
        "client_secret_1.json",
    ):
        assert scan.scan_blob(name, b"cualquier cosa"), name
    assert scan.scan_blob(".env.example", b"PERCHAS_PORT=8765\n") == []


def test_binarios_y_archivos_de_hashes_se_omiten() -> None:
    assert scan.scan_blob("imagen.png", b"\x00\x01" + SK_ANT.encode()) == []
    hashes = f"pkg==1.0 \\\n    --hash=sha256:{'ab' * 32}\n"
    assert scan.scan_blob("requirements.txt", hashes.encode()) == []


def test_el_informe_no_imprime_el_secreto_completo() -> None:
    finding = scan.scan_text("a.py", f'x = "{SK_ANT}"')[0]
    assert SK_ANT not in finding.preview
    assert finding.line == 1


def test_linea_base_acepta_hallazgos_conocidos(tmp_path: Path) -> None:
    findings = scan.scan_text("t.py", f'x = "{SK_ANT}"')
    baseline = tmp_path / "base.json"
    scan.write_baseline(findings, baseline)
    data = json.loads(baseline.read_text(encoding="utf-8"))
    assert SK_ANT not in baseline.read_text(encoding="utf-8")  # solo huellas
    assert set(data["fingerprints"]) == {f.fingerprint for f in findings}
    accepted = scan.load_baseline(baseline)
    assert all(f.fingerprint in accepted for f in findings)
    nuevo = scan.scan_text("t.py", f'y = "{META}"')
    assert nuevo
    assert all(f.fingerprint not in accepted for f in nuevo)


def test_entropia_de_shannon() -> None:
    assert scan.shannon_entropy("") == 0
    assert scan.shannon_entropy("aaaa") == 0
    assert scan.shannon_entropy("abcd") == pytest.approx(2.0)


def test_main_bloquea_y_pasa(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scan, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(scan, "BASELINE_PATH", tmp_path / "sin_base.json")
    (tmp_path / "malo.py").write_text(f'TOKEN = "{SK_ANT}"\n', encoding="utf-8")
    (tmp_path / "bueno.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(scan, "load_baseline", lambda *_a, **_k: set())
    assert scan.main(["bueno.py"]) == 0
    assert scan.main(["malo.py"]) == 1


def test_main_con_archivo_en_stage_simulado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scan, "staged_files", lambda: ["secreto.py", "ok.py"])
    blobs = {"secreto.py": f'k = "{AWS}"\n'.encode(), "ok.py": b"x = 1\n"}
    monkeypatch.setattr(scan, "staged_blob", lambda path: blobs[path])
    monkeypatch.setattr(scan, "load_baseline", lambda *_a, **_k: set())
    assert scan.main(["--staged"]) == 1
    monkeypatch.setattr(scan, "staged_files", lambda: ["ok.py"])
    assert scan.main(["--staged"]) == 0


def test_el_repositorio_actual_esta_limpio() -> None:
    """Todos los archivos versionados pasan el escáner (con la línea base revisada)."""
    assert scan.scan_paths(scan.tracked_files(), staged=False) == []
