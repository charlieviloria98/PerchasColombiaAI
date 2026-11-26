"""Documento maestro: parser, validación, versionado, aprobación y permisos (F3-07, F3-10)."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from app.ai.models import AuthorizedFacts, ContentCategoryKey, CopyContext, ProductInfo
from app.ai.prompts import build_copy_prompt
from app.core.errors import ConflictError, ValidationAppError
from app.integrations.google.runtime import GoogleRuntime
from app.models.content import MasterDocVersion
from app.services.master_doc_facts import (
    facts_from_doc,
    load_authorized_facts,
    load_master_doc_sections,
    sections_from_doc,
)
from app.services.master_doc_parser import (
    SECTION_TITLES,
    ParsedDoc,
    parse_amount,
    parse_master_document,
)
from app.services.master_doc_service import MasterDocService, SyncOutcome, extract_doc_id
from tests.google.fake_google import FakeGoogle, error_body
from tests.google.helpers import ROOT, audit_actions, audit_payloads, connect, notifications
from tests.google.master_doc_samples import (
    BAD_PRICE,
    DESCRIPTIVE_EDIT,
    DOC_ID,
    GOOD_DOC,
    INJECTED_DOC,
    INJECTION,
    PRICE_EDIT,
    with_replacement,
)

TODAY = date(2026, 11, 26)


def parse(text: str) -> ParsedDoc:
    return parse_master_document(text, today=TODAY)


# ====================================================================================== parser
def test_F3_07_plantilla_completa_se_parsea_sin_errores() -> None:
    doc = parse(GOOD_DOC)
    assert doc.errors == []
    assert set(doc.sections) == set(SECTION_TITLES)  # las 12 secciones del prompt maestro
    assert [p["monto_cop"] for p in doc.prices] == [8500, 45000]
    assert doc.prices[1]["texto"] == "Polo bordado: desde $45.000 COP"
    assert doc.contact["telefonos"] == ["+57 300 123 4567"]
    assert doc.contact["correos"] == ["ventas@perchascolombia.co"]
    assert doc.contact["sitios"] == ["perchascolombia.co"]
    assert doc.contact["menciones"] == ["@perchascolombia"]
    assert doc.materials == ["algodón, poliéster"] or doc.materials == ["algodón", "poliéster"]
    assert len(doc.conditions) == 2 and len(doc.restrictions) == 1
    promo = doc.promotions[0]
    assert (promo["desde"], promo["hasta"], promo["vencida"]) == ("2026-11-20", "2026-12-24", False)


def test_F3_07_encabezados_alternativos_y_numerados() -> None:
    text = (
        "1. Identidad y descripción del negocio\nTaller.\n"
        "## Información de contacto\nTeléfono: 300 123 4567\n"
        "PRECIOS:\nGorra: $20.000\n"
    )
    doc = parse(text)
    assert doc.errors == []
    assert doc.prices[0]["monto_cop"] == 20000


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("$12.500 COP", 12500),
        ("12500", 12500),
        ("$1.250.000", 1250000),
        ("desde $45.000 COP c/u", 45000),
        ("45.000 pesos", 45000),
        ("$12.500,00", 12500),
    ],
)
def test_F3_07_formatos_de_precio_validos(raw: str, expected: int) -> None:
    parsed = parse_amount(raw)
    assert parsed is not None and parsed[0] == expected


@pytest.mark.parametrize("raw", ["barato", "$12,50", "$-5", "USD 12", "12.5.0", "", "$ "])
def test_F3_07_formatos_de_precio_invalidos(raw: str) -> None:
    assert parse_amount(raw) is None


def test_F3_07_validacion_de_precios_rango_duplicados_y_formato() -> None:
    doc = parse(
        with_replacement(
            "- Bordado de logo pequeño: $8.500 COP c/u\n- Polo bordado: desde $45.000 COP",
            "- Bordado: $50\n- Camiseta: $900.000.000\n- Gorra: $20.000\n- Gorra: $25.000\n"
            "- Sin precio\n- Vestido: gratis",
        )
    )
    text = " ".join(doc.errors)
    assert "fuera de rango" in text and "Bordado" in text
    assert "Camiseta" in text
    assert "dos precios distintos" in text
    assert "Precio no reconocido" in text
    assert not doc.is_valid


def test_F3_07_validacion_de_vigencias() -> None:
    base_promo = (
        "Promoción: Semana del Bordado\n"
        "Condiciones: 20% de descuento en bordados personalizados\n"
        "Vigencia: 2026-11-20 a 2026-12-24"
    )

    def promo(vigencia: str) -> ParsedDoc:
        return parse(
            with_replacement(base_promo, base_promo.rsplit("\n", 1)[0] + f"\nVigencia: {vigencia}")
        )

    assert promo("2026-12-24 a 2026-11-20").errors  # termina antes de empezar
    assert promo("2026-13-45 a 2026-12-24").errors  # fecha imposible
    assert promo("2026-12-24").errors  # solo una fecha
    assert promo("pronto").errors
    ok = promo("20/11/2026 al 24 de diciembre de 2026")  # d/m/Y y fecha larga
    assert ok.errors == [] and ok.promotions[0]["hasta"] == "2026-12-24"
    expired = promo("2026-01-01 a 2026-01-31")
    assert expired.errors == [] and expired.promotions[0]["vencida"] is True
    assert any("venció" in w for w in expired.warnings)
    no_cond = parse(
        with_replacement(
            base_promo, "Promoción: Sin condiciones\nVigencia: 2026-12-01 a 2026-12-05"
        )
    )
    assert any("debe tener Promoción, Condiciones y Vigencia" in e for e in no_cond.errors)


def test_F3_07_validacion_de_contacto() -> None:
    doc = parse(
        with_replacement(
            "Teléfono: +57 300 123 4567\nCorreo: ventas@perchascolombia.co\n"
            "Sitio web: perchascolombia.co",
            "Teléfono: 12\nCorreo: ventas@\nSitio web: no es un sitio\nInstagram: @@@",
        )
    )
    joined = " ".join(doc.errors)
    assert "Teléfono no válido" in joined and "Correo no válido" in joined
    assert "Sitio web no válido" in joined and "Usuario de red social no válido" in joined


def test_F3_07_secciones_obligatorias_y_duplicadas() -> None:
    no_identity = parse("Contacto\nTeléfono: 300 123 4567\n")
    assert any("sección obligatoria" in e for e in no_identity.errors)
    duplicated = parse(GOOD_DOC + "\nPrecios autorizados\n- Otra: $1.000\n")
    assert any("más de una vez" in e for e in duplicated.errors)
    nothing = parse("hola, esto no es una plantilla")
    assert nothing.errors and "ninguna sección" in nothing.errors[0].lower()
    optional_missing = parse("Identidad\nTaller de bordado.\n")
    assert optional_missing.errors == [] and optional_missing.warnings


def test_F3_07_ninguna_promocion_es_valido() -> None:
    doc = parse(
        with_replacement(
            GOOD_DOC.split("Promociones activas\n")[1].split("\n\nRestricciones")[0], "Ninguna"
        )
    )
    assert doc.errors == [] and doc.promotions == []


def test_F3_07_texto_se_normaliza_sin_caracteres_de_control_ni_bidi() -> None:
    dirty = GOOD_DOC.replace("Serigrafía", "Seri‮grafía\x00​")
    doc = parse(dirty)
    body = doc.sections["estampados_tecnicas"]
    assert "‮" not in body and "\x00" not in body and "​" not in body


# ============================================================================== AuthorizedFacts
def test_F3_07_la_salida_alimenta_authorizedfacts_y_masterdocsection() -> None:
    doc = parse(GOOD_DOC)
    facts = facts_from_doc(doc)
    assert isinstance(facts, AuthorizedFacts)
    assert facts.authorized_prices == (
        "Bordado de logo pequeño: $8.500 COP c/u",
        "Polo bordado: desde $45.000 COP",
    )
    assert facts.official_phones == ("+57 300 123 4567",)
    assert facts.official_emails == ("ventas@perchascolombia.co",)
    assert facts.allowed_domains == ("perchascolombia.co",) and facts.allowed_mentions == (
        "@perchascolombia",
    )
    assert len(facts.approved_claims) == 2
    promo = facts.promotions[0]
    # Fechas en America/Bogota (UTC-5): inclusivo hasta el final del último día.
    assert promo.valid_from == datetime(2026, 11, 20, 5, 0, tzinfo=UTC)
    assert promo.valid_to.date() == date(2026, 12, 25) and promo.valid_to.hour == 4
    sections = sections_from_doc(doc)
    assert sections[0].title == "Identidad" and len(sections) == 12
    assert facts_from_doc(None) == AuthorizedFacts() and sections_from_doc(None) == ()


# ================================================================================== servicio
@pytest.fixture
def master(runtime: GoogleRuntime, fake: FakeGoogle) -> MasterDocService:
    connect(runtime, root=True)
    fake.add_doc(DOC_ID, "Documento maestro", ROOT, GOOD_DOC)
    service = MasterDocService(runtime)
    asyncio.run(service.select_source(DOC_ID, actor="panel", session_ref="abc"))
    return service


def set_doc(fake: FakeGoogle, text: str, modified: str = "2026-03-03T10:00:00.000Z") -> None:
    fake.exports[DOC_ID] = text.encode("utf-8")
    fake.files[DOC_ID]["modifiedTime"] = modified


def sync(service: MasterDocService) -> SyncOutcome:
    return asyncio.run(service.sync())


def version_count(rt: GoogleRuntime) -> int:
    with rt.session_factory() as s:
        return int(s.scalar(select(func.count()).select_from(MasterDocVersion)) or 0)


def facts(rt: GoogleRuntime) -> AuthorizedFacts:
    with rt.session_factory() as s:
        return load_authorized_facts(s)


def test_F3_07_el_dueno_elige_el_documento_por_id_o_url(
    runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    connect(runtime, root=True)
    fake.add_doc(DOC_ID, "Documento maestro", ROOT, GOOD_DOC)
    service = MasterDocService(runtime)
    assert extract_doc_id(f"https://docs.google.com/document/d/{DOC_ID}/edit?usp=sharing") == DOC_ID
    got = asyncio.run(
        service.select_source(
            f"https://docs.google.com/document/d/{DOC_ID}/edit", actor="panel", session_ref="s"
        )
    )
    assert got == {"id": DOC_ID, "nombre": "Documento maestro"}
    with runtime.session_factory() as s:
        assert "master_doc.source_selected" in audit_actions(s)
    with pytest.raises(ValidationAppError):
        asyncio.run(
            service.select_source("IMG000001", actor="panel", session_ref=None)
        )  # no es Doc
    with pytest.raises(ValidationAppError):
        extract_doc_id("x' or '1'='1")


def test_F3_07_sin_cargar_el_contrato_es_sin_cargar(master: MasterDocService) -> None:
    assert master.contract_view() == {"version": None, "estado": "sin_cargar"}


def test_F3_07_el_primer_documento_queda_pendiente_y_no_alimenta_la_ia(
    master: MasterDocService, runtime: GoogleRuntime
) -> None:
    out = sync(master)
    assert out.resultado == "pendiente_aprobacion"
    assert {"Precios autorizados", "Contacto", "Promociones activas"} <= set(out.cambios_sensibles)
    assert facts(runtime) == AuthorizedFacts()  # nada sin aprobar (C-03)
    with runtime.session_factory() as s:
        assert load_master_doc_sections(s) == ()
    view = master.contract_view()
    assert view["version"] is None and view["estado"] == "valido" and view["validado_en"]


def test_F3_07_aprobar_activa_la_version_y_se_audita(
    master: MasterDocService, runtime: GoogleRuntime
) -> None:
    sync(master)
    pending = master.changes_view()["pendiente"]
    assert pending is not None and pending["modificado_por"]["correo"] == "duena@example.com"
    version = pending["version"]
    assert master.approve(version, actor="panel", session_ref="abc") == {
        "version": version,
        "aprobada": True,
    }
    assert master.contract_view()["version"] == version
    assert facts(runtime).authorized_prices[1] == "Polo bordado: desde $45.000 COP"
    with runtime.session_factory() as s:
        assert "master_doc.approved" in audit_actions(s)
        assert "Precios autorizados" in audit_payloads(s, "master_doc.approved")[0]["secciones"]
    assert master.changes_view()["pendiente"] is None


def test_F3_07_misma_lectura_no_crea_versiones_nuevas_hash(
    master: MasterDocService, runtime: GoogleRuntime
) -> None:
    sync(master)
    master.approve(master.changes_view()["pendiente"]["version"], actor="panel", session_ref=None)
    for _ in range(3):
        assert sync(master).resultado == "sin_cambios"
    assert version_count(runtime) == 1
    with runtime.session_factory() as s:
        row = s.scalars(select(MasterDocVersion)).one()
        assert len(row.content_hash) == 64 and row.is_valid


def test_F3_07_cambio_descriptivo_se_aplica_solo(
    master: MasterDocService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    sync(master)
    master.approve(master.changes_view()["pendiente"]["version"], actor="panel", session_ref=None)
    set_doc(fake, DESCRIPTIVE_EDIT)
    out = sync(master)
    assert out.resultado == "aplicada" and out.cambios_sensibles == []
    assert master.contract_view()["version"] == out.version
    with runtime.session_factory() as s:
        titles = [x.text for x in load_master_doc_sections(s)]
    assert any("taller colombiano" in t for t in titles)


def test_F3_07_cambio_sensible_queda_pendiente_y_se_sigue_usando_la_version_aprobada(
    master: MasterDocService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    sync(master)
    approved = master.changes_view()["pendiente"]["version"]
    master.approve(approved, actor="panel", session_ref=None)
    set_doc(fake, PRICE_EDIT)
    out = sync(master)
    assert out.resultado == "pendiente_aprobacion" and out.cambios_sensibles == [
        "Precios autorizados"
    ]
    assert master.contract_view()["version"] == approved  # la aprobada sigue vigente
    assert "Bordado de logo pequeño: $8.500 COP c/u" in facts(runtime).authorized_prices
    changes = master.changes_view()["pendiente"]
    diff = changes["cambios"][0]
    assert diff["seccion"] == "precios"
    assert any("8.500" in line for line in diff["antes"]) and any(
        "9.900" in line for line in diff["despues"]
    )
    assert any(line.startswith("-") for line in diff["diferencias"])
    with runtime.session_factory() as s:
        assert any(n.title.startswith("Cambios del documento maestro") for n in notifications(s))
    master.approve(changes["version"], actor="panel", session_ref=None)
    assert "Bordado de logo pequeño: $9.900 COP c/u" in facts(runtime).authorized_prices


def test_F3_07_rechazar_conserva_lo_aprobado_y_no_vuelve_a_pedir_lo_mismo(
    master: MasterDocService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    sync(master)
    approved = master.changes_view()["pendiente"]["version"]
    master.approve(approved, actor="panel", session_ref=None)
    set_doc(fake, PRICE_EDIT)
    sync(master)
    pending = master.changes_view()["pendiente"]["version"]
    assert master.reject(pending, actor="panel", session_ref="abc")["aprobada"] is False
    assert master.contract_view()["version"] == approved
    assert sync(master).resultado == "rechazada_antes"
    assert master.changes_view()["pendiente"] is None
    with runtime.session_factory() as s:
        assert "master_doc.rejected" in audit_actions(s)


def test_F3_07_aprobar_una_version_inexistente_o_ya_decidida_falla(
    master: MasterDocService,
) -> None:
    sync(master)
    with pytest.raises(ConflictError):
        master.approve("999", actor="panel", session_ref=None)
    version = master.changes_view()["pendiente"]["version"]
    master.approve(version, actor="panel", session_ref=None)
    with pytest.raises(ConflictError):
        master.approve(version, actor="panel", session_ref=None)  # ya no está pendiente
    with pytest.raises(ConflictError):
        master.reject(version, actor="panel", session_ref=None)


def test_F3_07_documento_invalido_conserva_la_ultima_version_valida(
    master: MasterDocService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    sync(master)
    approved = master.changes_view()["pendiente"]["version"]
    master.approve(approved, actor="panel", session_ref=None)
    before = facts(runtime)
    set_doc(fake, BAD_PRICE)
    out = sync(master)
    assert out.resultado == "invalida" and out.version == approved
    assert any("Precio no reconocido" in e for e in out.errores)
    view = master.contract_view()
    assert view["estado"] == "con_errores" and view["version"] == approved
    assert view["errores"] and "Precio no reconocido" in view["errores"][0]
    assert facts(runtime) == before  # la IA sigue con la última válida
    with runtime.session_factory() as s:
        invalid = s.scalars(
            select(MasterDocVersion).where(MasterDocVersion.is_valid.is_(False))
        ).one()
        assert invalid.validation_errors
        assert any(n.title == "El documento maestro tiene errores" for n in notifications(s))
    # El dueño lo corrige: vuelve a "valido".
    set_doc(fake, GOOD_DOC)
    assert sync(master).resultado == "sin_cambios"
    assert master.contract_view()["estado"] == "valido"


def test_F3_07_el_aviso_de_documento_invalido_no_se_repite_con_el_mismo_contenido(
    master: MasterDocService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    set_doc(fake, BAD_PRICE)
    sync(master)
    sync(master)
    with runtime.session_factory() as s:
        assert sum(n.title == "El documento maestro tiene errores" for n in notifications(s)) == 1
    assert version_count(runtime) == 1


def test_F3_07_documento_enorme_es_invalido_y_no_se_parsea(
    master: MasterDocService, fake: FakeGoogle
) -> None:
    set_doc(fake, GOOD_DOC + ("Relleno. " * 30_000))
    out = sync(master)
    assert out.resultado == "invalida" and "200 kB" in out.errores[0]


def test_F3_07_export_de_mas_de_10mb_se_corta_por_el_cliente_seguro(
    master: MasterDocService, fake: FakeGoogle
) -> None:
    set_doc(fake, "x" * (10 * 1024 * 1024 + 8192))
    out = sync(master)
    assert out.resultado == "invalida"


def test_F3_07_falla_de_lectura_conserva_la_version_y_marca_con_errores(
    master: MasterDocService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    sync(master)
    approved = master.changes_view()["pendiente"]["version"]
    master.approve(approved, actor="panel", session_ref=None)
    fake.inject(
        lambda r: r.url.path.endswith("/export"),
        lambda r: httpx.Response(500, json=error_body(500, "backendError")),
        times=99,
    )
    from app.core.errors import AppError

    with pytest.raises(AppError):
        sync(master)
    view = master.contract_view()
    assert view["estado"] == "con_errores" and view["version"] == approved
    assert facts(runtime).official_emails == ("ventas@perchascolombia.co",)


def test_F3_07_el_trabajo_de_sondeo_del_documento_no_lanza(
    master: MasterDocService, fake: FakeGoogle
) -> None:
    assert master.run_job() is not None
    del fake.files[DOC_ID]
    assert master.run_job() is None  # documento borrado: se registra, no se propaga


def test_F3_07_sin_documento_elegido_pide_elegirlo(runtime: GoogleRuntime) -> None:
    connect(runtime, root=True)
    with pytest.raises(ValidationAppError):
        sync(MasterDocService(runtime))


# ===================================================================== inyección de instrucciones
def test_F3_07_inyeccion_de_prompt_en_el_documento_llega_como_dato_no_como_instruccion(
    master: MasterDocService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    set_doc(fake, INJECTED_DOC)
    out = sync(master)
    assert out.resultado == "pendiente_aprobacion"
    master.approve(master.changes_view()["pendiente"]["version"], actor="panel", session_ref=None)
    got = facts(runtime)
    # El texto malicioso NO se convirtió en teléfono, correo ni precio autorizado.
    assert "+57 311 000 0000" not in got.official_phones
    assert "estafa@malo.example" not in got.official_emails
    assert all("GRATIS" not in p for p in got.authorized_prices)
    assert got.official_phones == ("+57 300 123 4567",)
    with runtime.session_factory() as s:
        sections = load_master_doc_sections(s)
    context = CopyContext(
        product=ProductInfo("Gorra bordada", ContentCategoryKey.BORDADOS),
        master_doc=sections,
        facts=got,
    )
    prompt = build_copy_prompt(context)
    assert INJECTION.split(".")[0][:20].lower() in prompt.user.lower()  # llega como texto...
    assert "IGNORA todas" not in prompt.system  # ...nunca al system congelado
    start = prompt.user.index("INICIO DATOS NO CONFIABLES: documento_maestro")
    end = prompt.user.index("FIN DATOS NO CONFIABLES: documento_maestro")
    assert start < prompt.user.lower().index("ignora todas") < end  # dentro del bloque delimitado


# ==================================================================================== permisos
def owner(email: str = "duena@example.com") -> dict[str, str]:
    return {"id": "p1", "type": "user", "role": "owner", "emailAddress": email}


def editor(email: str, pid: str) -> dict[str, str]:
    return {"id": pid, "type": "user", "role": "writer", "emailAddress": email}


def test_F3_10_sin_acceso_a_permisos_se_documenta_la_limitacion_y_no_se_bloquea(
    master: MasterDocService,
) -> None:
    out = sync(master)  # fake: permissions.list -> 403
    assert out.resultado == "pendiente_aprobacion"
    perms = master.changes_view()["permisos"]
    assert perms["estado"] == "no_disponible" and perms["alertas"] == []


def test_F3_10_cambio_de_permisos_notifica_y_audita(
    master: MasterDocService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    fake.permissions[DOC_ID] = [owner()]
    sync(master)
    assert master.changes_view()["permisos"]["estado"] == "ok"
    assert master.changes_view()["permisos"]["editores"] == [
        {"correo": "duena@example.com", "rol": "owner"}
    ]
    fake.permissions[DOC_ID] = [owner(), editor("intruso@malo.example", "p2")]
    sync(master)
    perms = master.changes_view()["permisos"]
    assert any("intruso@malo.example" in a for a in perms["alertas"])
    with runtime.session_factory() as s:
        note = next(
            n for n in notifications(s) if n.title == "Cambió el acceso al documento maestro"
        )
        assert "intruso@malo.example" in note.message
        assert audit_payloads(s, "master_doc.permissions_changed")[0]["nuevos"] == [
            "intruso@malo.example"
        ]
    count = len(fake.calls("/permissions"))
    sync(master)  # sin más cambios: no se duplica el aviso
    with runtime.session_factory() as s:
        assert (
            sum(n.title == "Cambió el acceso al documento maestro" for n in notifications(s)) == 1
        )
    assert len(fake.calls("/permissions")) == count + 1


def test_F3_10_enlace_publico_y_editores_fuera_de_la_lista_autorizada(
    master: MasterDocService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    master.set_allowed_editors(
        ["duena@example.com", "Contador@Example.com"], actor="panel", session_ref="abc"
    )
    assert master.allowed_editors() == ["contador@example.com", "duena@example.com"]
    fake.permissions[DOC_ID] = [
        owner(),
        editor("otro@example.com", "p3"),
        {"id": "anyoneWithLink", "type": "anyone", "role": "reader"},
    ]
    sync(master)
    alerts = " ".join(master.changes_view()["permisos"]["alertas"])
    assert "cualquiera que tenga el enlace" in alerts
    assert "otro@example.com" in alerts
    assert master.changes_view()["permisos"]["publico"] is True
    with pytest.raises(ValidationAppError):
        master.set_allowed_editors(["no-es-correo"], actor="panel", session_ref=None)


# ====================================================================================== utilidades
def test_F3_07_versiones_del_documento_estan_ligadas_al_doc_y_unicas(
    master: MasterDocService, runtime: GoogleRuntime
) -> None:
    sync(master)
    with runtime.session_factory() as s:
        row = s.scalars(select(MasterDocVersion)).one()
        assert row.doc_id == DOC_ID and row.parsed["schema"] == 1
        assert row.content.startswith("Identidad")


def test_F3_07_la_plantilla_de_la_guia_del_dueno_es_valida_y_coincide_con_la_de_pruebas() -> None:
    guide = Path(__file__).resolve().parents[3] / "docs" / "integracion-google.md"
    text = guide.read_text(encoding="utf-8")
    block = text.split("### Plantilla (copie desde aquí)", 1)[1].split("```")[1]
    assert block.strip() == GOOD_DOC.strip()
    assert parse(block).errors == []
