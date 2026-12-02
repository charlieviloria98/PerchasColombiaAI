"""``ReadBudget``: libro del presupuesto de lecturas de pago (ADR-025).

La reserva se escribe ANTES de llamar al proveedor (fila ``RESERVADA`` con el costo estimado):
si el proceso muere a mitad de la llamada, el gasto ya cuenta. Al exceder el límite se pausa el
resto del mes. Al llegar al 80 % se avisa una sola vez al mes. El costo es una estimación y hay
que conciliarlo a mano en el panel de ScrapeCreators.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.automation.db import write_session
from app.core.clock import Clock
from app.fuentes import constants as k
from app.fuentes.repository import (
    MICRO,
    FuentesConfig,
    FuentesRepository,
    load_config,
    month_of,
    save_config,
)
from app.models.config_models import Setting
from app.models.fuentes import FuenteLectura


@dataclass(frozen=True)
class Reservation:
    ok: bool
    reading_id: int | None = None
    #: ``True`` solo la primera vez del mes que el gasto llega al 80 %.
    warn_80: bool = False
    #: ``True`` si esta reserva acaba de pausar el mes por exceder el límite.
    newly_paused: bool = False
    reason: str | None = None


@dataclass(frozen=True)
class BudgetStatus:
    mes: str
    gastado_usd: float
    limite_usd: float
    pausado: bool


class ReadBudget:
    def __init__(self, factory: sessionmaker[Session], clock: Clock) -> None:
        self._factory = factory
        self._clock = clock

    # ------------------------------------------------------------------ consulta
    def status(self) -> BudgetStatus:
        month = month_of(self._clock.now())
        with self._factory() as session:
            config = load_config(session)
            spent = FuentesRepository(session).spent_micro(month)
        return BudgetStatus(
            mes=month,
            gastado_usd=round(spent / MICRO, 6),
            limite_usd=config.presupuesto_mensual_usd,
            pausado=config.pausa_presupuesto_mes == month,
        )

    # ------------------------------------------------------------------ reserva
    def reserve(self, fuente_id: int | None, tool: str, origin: str) -> Reservation:
        now = self._clock.now()
        month = month_of(now)
        with write_session(self._factory) as session:
            config = load_config(session)
            repo = FuentesRepository(session)
            if config.pausa_presupuesto_mes == month:
                return Reservation(False, reason="El presupuesto del mes está en pausa.")
            cost = config.costo_micro
            spent = repo.spent_micro(month)
            if spent + cost > config.limite_micro:
                paused = config.model_copy(update={"pausa_presupuesto_mes": month})
                save_config(session, paused, now)
                return Reservation(
                    False, newly_paused=True, reason="Se alcanzó el presupuesto mensual."
                )
            row = FuenteLectura(
                fuente_id=fuente_id,
                herramienta=tool,
                origen=origin,
                iniciada_en=now,
                resultado="RESERVADA",
                items_recibidos=0,
                costo_micro_usd=cost,
                mes_local=month,
            )
            session.add(row)
            session.flush()
            warn = self._crossed_80(session, config, spent, spent + cost, month)
            return Reservation(True, reading_id=row.id, warn_80=warn)

    @staticmethod
    def _crossed_80(
        session: Session,
        config: FuentesConfig,
        before: int,
        after: int,
        month: str,
    ) -> bool:
        threshold = config.limite_micro * k.BUDGET_WARN_RATIO
        if config.limite_micro <= 0 or not (before < threshold <= after):
            return False
        key = f"{k.KEY_NOTICE_PREFIX}80"
        row = session.get(Setting, key)
        if row is not None and row.value == month:
            return False
        if row is None:
            session.add(Setting(key=key, value=month, description="Aviso del 80 % del presupuesto"))
        else:
            row.value = month
        return True

    # ------------------------------------------------------------------ cierre
    def close(
        self,
        reading_id: int,
        result: str,
        *,
        items: int = 0,
        log_id: str | None = None,
        refund: bool = False,
    ) -> None:
        """Cierra la fila. ``refund=True`` solo si la llamada NUNCA salió (no hubo cobro)."""
        with write_session(self._factory) as session:
            row = session.get(FuenteLectura, reading_id)
            if row is None:
                return
            row.resultado = result
            if refund:
                row.costo_micro_usd = 0
            row.items_recibidos = items
            row.log_id = log_id[:100] if log_id else None

    def pause_month(self) -> None:
        """Pausa el resto del mes (p. ej. por saldo agotado en el proveedor)."""
        now = self._clock.now()
        with write_session(self._factory) as session:
            config = load_config(session)
            save_config(
                session, config.model_copy(update={"pausa_presupuesto_mes": month_of(now)}), now
            )
