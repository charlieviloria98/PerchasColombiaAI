"""Genera docs/modelo-datos.md (ER en Mermaid + una tabla por entidad) desde los modelos ORM.

Uso (desde backend/, con el venv activo):
    python ../scripts/generar_modelo_datos.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import Table  # noqa: E402

from app.models import Base  # noqa: E402

DESCRIPCIONES: dict[str, str] = {
    "settings": "Ajustes editables desde el panel (clave/valor JSON). Nunca contiene secretos.",
    "secret_refs": "Referencia a un secreto: solo el NOMBRE de la credencial en el Administrador "
    "de credenciales de Windows, nunca el valor.",
    "platform_accounts": "Cuenta conectada (o simulada) de Facebook, Instagram, TikTok o WhatsApp.",
    "content_categories": "Categorías de contenido (bordados, estampados, dotaciones, camisas y polos).",
    "media_files": "Inventario de archivos de Google Drive. `drive_file_id` es único; los originales "
    "nunca se modifican.",
    "master_doc_versions": "Versiones leídas del documento maestro, con hash, contenido y validez.",
    "campaigns": "Campañas comerciales con vigencia y prioridad.",
    "campaign_products": "Productos asociados a una campaña.",
    "promotions": "Promociones con condiciones autorizadas y vigencia (nunca se publican vencidas).",
    "priority_rules": "Reglas de prioridad: protegidas o ajustables por la IA dentro de límites.",
    "schedule_slots": "Franjas horarias de publicación (hora local, zona America/Bogota).",
    "posts": "Contenido original: un medio y sus textos.",
    "post_targets": "Post x plataforma: estado, id externo y error. Único por (post_id, platform).",
    "jobs": "Cola persistente de trabajos con `idempotency_key` único e índice (status, run_at).",
    "job_events": "Eventos inmutables de cada job, encadenados por hash SHA-256 (triggers "
    "impiden UPDATE/DELETE).",
    "audit_events": "Auditoría inmutable encadenada por hash SHA-256 (triggers impiden "
    "UPDATE/DELETE; `verify_chain()` detecta manipulación).",
    "ai_generations": "Cada generación de texto: prompt, datos comerciales usados, modelo, tokens y costo.",
    "ai_usage_daily": "Uso diario de IA por modelo (tope de gasto).",
    "metrics": "Métricas por destino; `available=false` significa 'no disponible' (no se inventa).",
    "competitors": "Competidores (registro manual o sugeridos por la IA; solo fuentes públicas).",
    "notifications": "Notificaciones internas.",
    "error_log": "Errores operativos ya redactados (sin secretos).",
    "backups": "Respaldos (sin secretos) con hash SHA-256 de integridad.",
    "ad_budget_weeks": "Presupuesto semanal de publicidad (COP enteros) y gasto registrado.",
    "commercial_calendar": "Fechas comerciales y festivos de Colombia y Barranquilla.",
}


def _col_type(col: object) -> str:
    text = str(getattr(col, "type", ""))
    return text.replace("UTCDATETIME", "DATETIME(UTC)").replace("UTCDateTime", "DATETIME(UTC)")


def _notes(table: Table, name: str) -> str:
    col = table.c[name]
    notes: list[str] = []
    if col.primary_key:
        notes.append("PK")
    for fk in col.foreign_keys:
        ondelete = f", ON DELETE {fk.ondelete}" if fk.ondelete else ""
        notes.append(f"FK -> {fk.column.table.name}.{fk.column.name}{ondelete}")
    unique_single = col.unique or any(
        len(u.columns) == 1 and col in u.columns.values() for u in table.constraints if u.__class__.__name__ == "UniqueConstraint"
    )
    if unique_single:
        notes.append("único")
    enums = getattr(col.type, "enums", None)
    if enums:
        notes.append("valores: " + ", ".join(f"`{e}`" for e in enums))
    return "; ".join(notes)


def generar() -> str:
    tables = sorted(Base.metadata.tables.values(), key=lambda t: t.name)
    out: list[str] = [
        "# Modelo de datos",
        "",
        "Generado con `scripts/generar_modelo_datos.py` a partir de los modelos ORM "
        "(`backend/app/models`). Base de datos: SQLite en modo WAL, "
        "`%LOCALAPPDATA%\\PerchasColombiaAI\\data\\perchas.db`. Migraciones: Alembic "
        "(`backend/migrations`).",
        "",
        "Convenciones: fechas en UTC (`created_at`/`updated_at`); la conversión a "
        "America/Bogota ocurre solo en presentación y scheduler. Las tablas inmutables "
        "(`audit_events`, `job_events`) solo tienen `created_at`. Valores monetarios como enteros "
        "(COP en pesos; USD en micro-dólares).",
        "",
        "Estados de `jobs` y `post_targets`: `PENDIENTE -> PROGRAMADO -> PROCESANDO -> "
        "PUBLICADO | FALLIDO | REPROGRAMADO | OMITIDO`.",
        "",
        "## Diagrama entidad-relación",
        "",
        "```mermaid",
        "erDiagram",
    ]
    for t in tables:
        for col in t.columns:
            for fk in col.foreign_keys:
                parent = fk.column.table.name
                rel = "|o--o{" if col.nullable else "||--o{"
                out.append(f'    {parent} {rel} {t.name} : "{col.name}"')
    related = {t.name for t in tables for c in t.columns for _ in c.foreign_keys} | {
        fk.column.table.name for t in tables for c in t.columns for fk in c.foreign_keys
    }
    for t in tables:
        if t.name not in related:
            out.append(f"    {t.name}")
    out.append("```")
    out.append("")
    out.append("## Entidades")
    for t in tables:
        out += ["", f"### `{t.name}`", "", DESCRIPCIONES.get(t.name, ""), ""]
        out += ["| Columna | Tipo | Nulo | Notas |", "|---|---|---|---|"]
        for col in t.columns:
            nullable = "sí" if col.nullable else "no"
            out.append(f"| `{col.name}` | {_col_type(col)} | {nullable} | {_notes(t, col.name)} |")
        extras: list[str] = []
        for c in t.constraints:
            kind = c.__class__.__name__
            if kind == "UniqueConstraint" and len(c.columns) > 1:  # type: ignore[attr-defined]
                cols = ", ".join(x.name for x in c.columns)  # type: ignore[attr-defined]
                extras.append(f"Único compuesto: ({cols})")
        for idx in sorted(t.indexes, key=lambda i: str(i.name)):
            cols = ", ".join(c.name for c in idx.columns)
            extras.append(f"Índice `{idx.name}` ({cols})")
        if extras:
            out += ["", *[f"- {e}" for e in extras]]
    out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    target = ROOT / "docs" / "modelo-datos.md"
    target.write_text(generar(), encoding="utf-8", newline="\n")
    print(f"Escrito {target}")
