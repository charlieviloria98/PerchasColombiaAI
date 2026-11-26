"""Reglas puras del calendario comercial de Colombia / Barranquilla (sin base de datos).

Fuentes (investigación del 2026-11-26, ver ``docs/planificador.md``):

* Festivos: Ley 51 de 1983 (Emiliani) y Ley 2578 de 2026 (Chiquinquirá, 9 de julio), con la
  librería ``holidays`` (país CO). Marca ``verificada``.
* Carnaval de Barranquilla: sábado a martes anteriores al Miércoles de Ceniza (Pascua - 46 días),
  CALCULADO. Sin comunicado oficial de la organización: ``por confirmar``.
* Día de la Madre (2.º domingo de mayo), Día del Padre (3.er domingo de junio), Amor y Amistad
  (3.er sábado de septiembre), Black Friday (viernes tras el 4.º jueves de noviembre),
  Halloween (31 oct), Velitas (7 dic), Navidad y Fin de año: costumbre comercial calculada por
  regla. Marca ``verificada`` (la regla y las fechas 2027 se contrastaron con el informe).
* Regreso a clases (calendario A): ESTIMADO (último lunes de enero), ``por confirmar``.

Una propuesta nacida de estas fechas NUNCA crea descuentos ni ofertas.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final

import holidays

from app.models.enums import CalendarKind

SUPPORTED_YEARS: Final[tuple[int, ...]] = (2026, 2027, 2028)

SRC_HOLIDAYS: Final[str] = "Ley 51 de 1983; Ley 2578 de 2026; librería holidays (CO)"
SRC_CUSTOM: Final[str] = "Costumbre comercial (prensa); cálculo por regla"
SRC_CARNIVAL: Final[str] = "Cálculo desde la Pascua; prensa; sin comunicado oficial"
SRC_SCHOOL: Final[str] = "Estimación; MinEducación / SED Barranquilla sin resolución confirmada"


def easter(year: int) -> date:
    """Domingo de Pascua (algoritmo de Meeus/Jones/Butcher, calendario gregoriano)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month, day = divmod(h + ell - 7 * m + 114, 31)
    return date(year, month, day + 1)


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """``n``-ésimo día de la semana (lunes=0 ... domingo=6) del mes."""
    first = date(year, month, 1)
    first += timedelta(days=(weekday - first.weekday()) % 7)
    return first + timedelta(weeks=n - 1)


def last_weekday(year: int, month: int, weekday: int) -> date:
    following = date(year + (month == 12), month % 12 + 1, 1)
    last = following - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


@dataclass(frozen=True)
class CalendarEntry:
    """Una fecha del calendario con su regla, fuente y marca de verificación."""

    day: date
    name: str
    kind: CalendarKind
    region: str
    relevance: int
    source: str
    rule: str
    verified: bool
    event_key: str | None = None
    categories: tuple[str, ...] = ()
    lead_days: int | None = None


@dataclass(frozen=True)
class EventTemplate:
    key: str
    name: str
    categories: tuple[str, ...]
    lead_days: int
    relevance: int


# Slugs de ``ContentCategoryKey``: bordados, estampados, dotaciones, camisas_polos.
T_CARNIVAL: Final = EventTemplate(
    "carnaval", "Carnaval de Barranquilla", ("estampados", "camisas_polos"), 30, 90
)
T_SCHOOL: Final = EventTemplate(
    "regreso_a_clases", "Regreso a clases", ("bordados", "dotaciones", "camisas_polos"), 30, 70
)
T_WORK: Final = EventTemplate("dia_del_trabajo", "Día del Trabajo", ("dotaciones",), 21, 60)
T_MOTHER: Final = EventTemplate(
    "dia_de_la_madre", "Día de la Madre", ("bordados", "estampados"), 21, 95
)
T_FATHER: Final = EventTemplate(
    "dia_del_padre", "Día del Padre", ("estampados", "camisas_polos", "bordados"), 21, 85
)
T_LOVE: Final = EventTemplate(
    "amor_y_amistad", "Amor y Amistad", ("estampados", "bordados"), 14, 80
)
T_HALLOWEEN: Final = EventTemplate(
    "halloween", "Halloween / Día de los niños", ("estampados",), 14, 50
)
T_BLACK: Final = EventTemplate(
    "black_friday", "Black Friday", ("estampados", "camisas_polos"), 10, 85
)
T_VELITAS: Final = EventTemplate("velitas", "Noche de Velitas", ("estampados",), 14, 50)
T_XMAS: Final = EventTemplate("navidad", "Navidad", ("dotaciones", "bordados"), 30, 90)
T_NEWYEAR: Final = EventTemplate("fin_de_ano", "Fin de año", ("dotaciones",), 14, 60)

TEMPLATES: Final[tuple[EventTemplate, ...]] = (
    T_CARNIVAL,
    T_SCHOOL,
    T_WORK,
    T_MOTHER,
    T_FATHER,
    T_LOVE,
    T_HALLOWEEN,
    T_BLACK,
    T_VELITAS,
    T_XMAS,
    T_NEWYEAR,
)

TEMPLATE_BY_KEY: Final[dict[str, EventTemplate]] = {t.key: t for t in TEMPLATES}


def _clean_holiday_name(name: str) -> str:
    return name.replace(" (observado)", "").strip()


def _holiday_entries(year: int) -> list[CalendarEntry]:
    found = holidays.country_holidays("CO", years=year, language="es")
    entries: list[CalendarEntry] = []
    for day, raw in sorted(found.items()):
        observed = "(observado)" in raw
        rule = "Ley 51 de 1983: se traslada al lunes siguiente" if observed else "Festivo fijo"
        if "Chiquinquir" in raw:
            rule = "Ley 2578 de 2026 (art. 6), 9 de julio; " + rule
        entries.append(
            CalendarEntry(
                day=day,
                name=_clean_holiday_name(raw),
                kind=CalendarKind.FESTIVO,
                region="CO",
                relevance=20,
                source=SRC_HOLIDAYS,
                rule=rule,
                verified=True,
            )
        )
    return entries


def _custom(
    template: EventTemplate,
    day: date,
    rule: str,
    *,
    kind: CalendarKind = CalendarKind.COMERCIAL,
    source: str = SRC_CUSTOM,
    verified: bool = True,
    name: str | None = None,
    region: str = "CO",
) -> CalendarEntry:
    return CalendarEntry(
        day=day,
        name=name or template.name,
        kind=kind,
        region=region,
        relevance=template.relevance,
        source=source,
        rule=rule,
        verified=verified,
        event_key=template.key,
        categories=template.categories,
        lead_days=template.lead_days,
    )


def _commercial_entries(year: int) -> list[CalendarEntry]:
    ash = easter(year) - timedelta(days=46)
    out: list[CalendarEntry] = []
    for offset in (4, 3, 2, 1):  # sábado, domingo, lunes y martes de Carnaval
        out.append(
            _custom(
                T_CARNIVAL,
                ash - timedelta(days=offset),
                "Pascua - 46 días = Miércoles de Ceniza; Carnaval = sábado a martes anteriores",
                kind=CalendarKind.LOCAL,
                source=SRC_CARNIVAL,
                verified=False,
                region="Barranquilla",
            )
        )
    out.append(
        CalendarEntry(
            day=ash,
            name="Miércoles de Ceniza",
            kind=CalendarKind.LOCAL,
            region="Barranquilla",
            relevance=20,
            source=SRC_CARNIVAL,
            rule="Pascua - 46 días",
            verified=True,
        )
    )
    out.append(
        _custom(
            T_SCHOOL,
            last_weekday(year, 1, 0),
            "Estimado: último lunes de enero (calendario A); falta la resolución de la SED",
            kind=CalendarKind.LOCAL,
            source=SRC_SCHOOL,
            verified=False,
            name="Regreso a clases (por confirmar)",
            region="Barranquilla",
        )
    )
    out += [
        _custom(T_WORK, date(year, 5, 1), "1 de mayo (festivo fijo)", kind=CalendarKind.FESTIVO),
        _custom(T_MOTHER, nth_weekday(year, 5, 6, 2), "2.º domingo de mayo"),
        _custom(T_FATHER, nth_weekday(year, 6, 6, 3), "3.er domingo de junio"),
        _custom(T_LOVE, nth_weekday(year, 9, 5, 3), "3.er sábado de septiembre"),
        _custom(T_HALLOWEEN, date(year, 10, 31), "31 de octubre"),
        _custom(
            T_BLACK,
            nth_weekday(year, 11, 3, 4) + timedelta(days=1),
            "Viernes después del 4.º jueves de noviembre",
        ),
        _custom(T_VELITAS, date(year, 12, 7), "7 de diciembre", kind=CalendarKind.LOCAL),
        _custom(
            T_XMAS,
            date(year, 12, 25),
            "25 de diciembre (festivo fijo)",
            kind=CalendarKind.FESTIVO,
        ),
        _custom(T_NEWYEAR, date(year, 12, 31), "31 de diciembre"),
    ]
    return out


def build_entries(year: int) -> list[CalendarEntry]:
    """Todas las fechas de ``year``.

    Si un festivo coincide con un evento comercial (Día del Trabajo, Navidad) se FUSIONAN
    (misma fecha y nombre): el festivo conserva su fuente legal y suma las categorías.
    """
    entries = {(e.day, e.name): e for e in _holiday_entries(year)}
    for entry in _commercial_entries(year):
        existing = entries.get((entry.day, entry.name))
        if existing is None:
            entries[(entry.day, entry.name)] = entry
        else:
            entries[(entry.day, entry.name)] = CalendarEntry(
                day=existing.day,
                name=existing.name,
                kind=existing.kind,
                region=existing.region,
                relevance=max(existing.relevance, entry.relevance),
                source=existing.source,
                rule=f"{existing.rule}; {entry.rule}",
                verified=existing.verified,
                event_key=entry.event_key,
                categories=entry.categories,
                lead_days=entry.lead_days,
            )
    return sorted(entries.values(), key=lambda e: (e.day, e.name))
