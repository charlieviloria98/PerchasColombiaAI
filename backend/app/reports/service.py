"""Informes semanales y mensuales: se generan por un job y se consultan en el panel (RF-21)."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any, Final

from sqlalchemy.orm import Session

from app.analytics.aggregates import period_report_data
from app.analytics.periods import Kind, Period, last_completed, period_of
from app.analytics.recommendations import DISCLAIMER
from app.analytics.store import DocStore
from app.core.audit import AuditService
from app.core.clock import Clock
from app.core.errors import NotFoundError, ValidationAppError
from app.reports.csv_export import to_csv
from app.schemas.reports import ReportDetail, ReportItem, ReportPage

logger = logging.getLogger(__name__)

PREFIX: Final[str] = "report."
SECTIONS: Final[tuple[str, ...]] = (
    "por_red",
    "por_categoria",
    "por_franja",
    "por_tipo",
    "por_campana",
)
CSV_COLUMNS: Final[tuple[str, ...]] = (
    "seccion",
    "clave",
    "publicaciones",
    "con_datos",
    "alcance",
    "interacciones",
    "guardados",
    "comentarios",
    "compartidos",
    "vistas",
    "clics",
    "tasa_interaccion",
)


def _summary(data: dict[str, Any]) -> list[str]:
    totals = data["totales"]
    lines = [
        f"Publicaciones del periodo: {totals['publicaciones']}; "
        f"con métricas: {totals['con_datos']}."
    ]
    if totals["con_datos"] == 0:
        lines.append("Aún no hay métricas registradas para este periodo.")
    else:
        lines.append(
            f"Alcance total: {totals['alcance']}; interacciones: {totals['interacciones']}."
        )
        change = data["comparacion"].get("alcance_pct")
        if change is not None:
            sign = "más" if change >= 0 else "menos"
            lines.append(
                f"Frente al periodo anterior el alcance es {abs(change)}% {sign} "
                f"({data['anterior']['etiqueta']})."
            )
    if data.get("simulado"):
        lines.append("Las cifras provienen del SIMULADOR: no son datos reales de las redes.")
    lines.append(DISCLAIMER)
    return lines


class ReportService:
    def __init__(self, session: Session, clock: Clock, *, audit_key: bytes | None = None) -> None:
        self._session = session
        self._clock = clock
        self._store = DocStore(session)
        self._audit = AuditService(session, clock, audit_key)

    @staticmethod
    def _key(kind: str, label: str) -> str:
        return f"{PREFIX}{kind}.{label}"

    # ------------------------------------------------------------------ generación
    def generate(self, kind: Kind, day: date | None = None, *, replace: bool = False) -> ReportItem:
        """Genera (una sola vez por periodo; ``replace`` la regenera) el informe del periodo."""
        if kind not in ("semanal", "mensual"):
            raise ValidationAppError("El tipo de informe debe ser semanal o mensual.")
        period = period_of(kind, day) if day else last_completed(kind, self._clock)
        return self._generate_for(period, replace=replace)

    def _generate_for(self, period: Period, *, replace: bool) -> ReportItem:
        key = self._key(period.kind, period.label)
        existing = self._store.get(key)
        if isinstance(existing, dict) and not replace:
            return self._item(existing)
        data = period_report_data(self._session, period)
        report_id = (
            existing["id"] if isinstance(existing, dict) else self._store.next_id("informes")
        )
        record = {
            "id": report_id,
            "tipo": period.kind,
            "periodo": period.label,
            "creado_en": self._clock.now().isoformat(),
            "contenido": {**data, "resumen": _summary(data), "aviso": DISCLAIMER},
        }
        self._store.put(key, record, "Informe generado")
        self._audit.record(
            actor="sistema",
            action="reports.generate",
            entity_type="reports",
            entity_id=str(report_id),
            payload={"tipo": period.kind, "periodo": period.label},
        )
        self._session.commit()
        return self._item(record)

    def generate_missing(self) -> list[ReportItem]:
        """Job: asegura el informe de la última semana y del último mes terminados."""
        created: list[ReportItem] = []
        kinds: tuple[Kind, Kind] = ("semanal", "mensual")
        for kind in kinds:
            period = last_completed(kind, self._clock)
            if self._store.get(self._key(period.kind, period.label)) is None:
                created.append(self._generate_for(period, replace=False))
        return created

    # ------------------------------------------------------------------ consulta
    @staticmethod
    def _item(record: dict[str, Any]) -> ReportItem:
        return ReportItem(
            id=record["id"],
            tipo=record["tipo"],
            periodo=record["periodo"],
            creado_en=record["creado_en"],
        )

    def _records(self) -> list[dict[str, Any]]:
        rows = [v for _, v in self._store.with_prefix(PREFIX) if isinstance(v, dict)]
        return sorted(rows, key=lambda r: (str(r["periodo"]), int(r["id"])), reverse=True)

    def list_reports(
        self, kind: str | None = None, page: int = 1, page_size: int = 20
    ) -> ReportPage:
        rows = [r for r in self._records() if kind is None or r["tipo"] == kind]
        start = (page - 1) * page_size
        return ReportPage(
            items=[self._item(r) for r in rows[start : start + page_size]],
            total=len(rows),
            page=page,
            page_size=page_size,
        )

    def _find(self, report_id: int) -> dict[str, Any]:
        for record in self._records():
            if record["id"] == report_id:
                return record
        raise NotFoundError("No se encontró el informe.")

    def get(self, report_id: int) -> ReportDetail:
        record = self._find(report_id)
        return ReportDetail(**self._item(record).model_dump(), contenido=record["contenido"])

    # ------------------------------------------------------------------ CSV
    def export_csv(self, report_id: int) -> tuple[str, str]:
        """Devuelve ``(nombre_de_archivo, contenido)``. El nombre lo genera la app."""
        record = self._find(report_id)
        content = record["contenido"]
        rows: list[list[Any]] = [self._row("total", content["totales"])]
        for section in SECTIONS:
            rows.extend(self._row(section, entry) for entry in content[section])
        name = f"informe-{record['tipo']}-{record['periodo']}.csv"
        return name, to_csv(CSV_COLUMNS, rows)

    @staticmethod
    def _row(section: str, entry: dict[str, Any]) -> list[Any]:
        return [section, *(entry.get(col) for col in CSV_COLUMNS[1:])]
