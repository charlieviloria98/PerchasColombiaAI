"""Control de costos de IA (T-39, F5-07, F5-08).

* ``CostGuard.check_before_call`` se ejecuta ANTES de cada llamada: si el gasto del mes (o del
  día) alcanzó el tope, lanza ``AIBudgetExceededError`` y crea la notificación. Con ``tope = 0``
  la IA queda bloqueada (nunca significa "sin límite").
* ``CostGuard.record`` guarda cada intento en ``ai_generations`` (prompt redactado y su hash,
  datos comerciales usados, modelo, tokens, costo y resultado del validador con el motivo) y
  acumula ``ai_usage_daily``. Al cruzar el 80 % crea un aviso (una vez por mes).
* Los tokens de caché y los metadatos que la tabla no tiene como columna (hash del prompt,
  versión, llamadas, fallback, ``request_id``) van en ``commercial_data["trazabilidad"]``.

El mes y el día se calculan en la zona de presentación (America/Bogota); la BD guarda UTC.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any, Final

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.budget import use_gate
from app.ai.errors import AIBudgetExceededError, AIError
from app.ai.models import AuthorizedFacts, GenerationMeta, TokenUsage
from app.ai.prompts import redact_bounded
from app.core.clock import Clock, to_local
from app.models.ai_analytics import AIGeneration, AIUsageDaily, Notification
from app.models.enums import AIGenerationStatus, NotificationLevel
from app.schemas.settings import IaConfig
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)

MICRO: Final[int] = 1_000_000
WARNING_FRACTION: Final[float] = 0.8
#: Tope diario = 25 % del mensual (la configuración solo guarda el mensual).
DAILY_FRACTION: Final[float] = 0.25
BUDGET_ENTITY: Final[str] = "ai_budget"
#: R-02: fila de ``ai_usage_daily`` para el gasto POSIBLEMENTE cobrado que no se pudo atribuir a
#: una generación (cancelación o excepción inesperada con una petición en vuelo).
UNCONFIRMED_MODEL: Final[str] = "no_confirmado"

#: Reservas en curso (M-02), compartidas por todos los ``CostGuard`` del proceso que usan la misma
#: base de datos (clave = identidad del motor/conexión). Se descuentan del tope antes de llamar.
_LEDGER_LOCK = threading.Lock()
_LEDGER: dict[int, int] = {}


def facts_to_json(facts: AuthorizedFacts) -> dict[str, Any]:
    """Datos comerciales en forma serializable (para ``commercial_data``)."""

    def default(value: object) -> str:
        if isinstance(value, datetime):
            return value.isoformat()
        raise TypeError(type(value).__name__)

    data: dict[str, Any] = json.loads(json.dumps(dataclasses.asdict(facts), default=default))
    return data


class CostGuard:
    def __init__(
        self,
        session: Session,
        clock: Clock,
        settings: Callable[[], IaConfig],
        *,
        daily_fraction: float = DAILY_FRACTION,
    ) -> None:
        self._session = session
        self._clock = clock
        self._settings = settings
        self._daily_fraction = daily_fraction
        self._held = 0  # reservas de ESTE guard (reservado + gasto real aún sin registrar)

    # -- consultas ---------------------------------------------------------------------------
    def _today(self) -> date:
        return to_local(self._clock.now()).date()

    def _month_start(self) -> date:
        return self._today().replace(day=1)

    def _next_month_start(self) -> date:
        start = self._month_start()
        return date(start.year + (start.month == 12), start.month % 12 + 1, 1)

    def monthly_cap_micro(self) -> int:
        return round(self._settings().tope_mensual_usd * MICRO)

    def daily_cap_micro(self) -> int:
        return round(self.monthly_cap_micro() * self._daily_fraction)

    def month_spent_micro(self) -> int:
        total = self._session.scalar(
            select(func.coalesce(func.sum(AIUsageDaily.cost_micro_usd), 0)).where(
                AIUsageDaily.day >= self._month_start(),
                AIUsageDaily.day < self._next_month_start(),
            )
        )
        return int(total or 0)

    def day_spent_micro(self) -> int:
        total = self._session.scalar(
            select(func.coalesce(func.sum(AIUsageDaily.cost_micro_usd), 0)).where(
                AIUsageDaily.day == self._today()
            )
        )
        return int(total or 0)

    # -- control -----------------------------------------------------------------------------
    def _reserved_micro(self) -> int:
        with _LEDGER_LOCK:
            return _LEDGER.get(id(self._session.get_bind()), 0)

    def check_before_call(self) -> None:
        """Bloquea la llamada si se alcanzó el tope mensual o diario (y avisa).

        Cuenta también lo reservado por otras llamadas en curso (M-02).
        """
        reserved = self._reserved_micro()
        month_cap = self.monthly_cap_micro()
        spent = self.month_spent_micro()
        if spent + reserved >= month_cap:
            self._notify_once("100", NotificationLevel.ERROR, "Tope mensual de IA alcanzado")
            self._session.commit()
            raise AIBudgetExceededError()
        if self.day_spent_micro() + reserved >= self.daily_cap_micro():
            self._notify_once(
                f"dia-{self._today().isoformat()}",
                NotificationLevel.ADVERTENCIA,
                "Tope diario de IA alcanzado",
            )
            self._session.commit()
            raise AIBudgetExceededError(
                "Se alcanzó el tope diario de gasto de IA. Se reanuda mañana."
            )

    # -- reserva atómica por llamada HTTP (M-02) -----------------------------------------------
    def reserve(self, estimate_micro: int) -> int:
        """Reserva el costo máximo de UNA petición; falla si gasto + reservas + costo > tope."""
        estimate = max(int(estimate_micro), 0)
        key = id(self._session.get_bind())
        message: str | None = None
        month_reached = False
        with _LEDGER_LOCK:
            reserved = _LEDGER.get(key, 0)
            spent = self.month_spent_micro()
            month_cap = self.monthly_cap_micro()
            if spent + reserved + estimate > month_cap or estimate > month_cap:
                month_reached = spent >= month_cap
                message = ""
            elif self.day_spent_micro() + reserved + estimate > self.daily_cap_micro():
                message = "Se alcanzó el tope diario de gasto de IA. Se reanuda mañana."
            else:
                _LEDGER[key] = reserved + estimate
                self._held += estimate
        if message is None:
            return estimate
        if month_reached:
            self._notify_once("100", NotificationLevel.ERROR, "Tope mensual de IA alcanzado")
            self._session.commit()
        raise AIBudgetExceededError(message) if message else AIBudgetExceededError()

    def settle(self, reserved_micro: int, actual_micro: int) -> None:
        """Cambia la reserva por el costo real; sigue contando hasta ``release_held``."""
        delta = max(int(actual_micro), 0) - reserved_micro
        key = id(self._session.get_bind())
        with _LEDGER_LOCK:
            _LEDGER[key] = max(_LEDGER.get(key, 0) + delta, 0)
            self._held += delta

    def release_held(self) -> None:
        """Libera lo retenido por este guard. Llamar DESPUÉS de registrar y confirmar el gasto."""
        key = id(self._session.get_bind())
        with _LEDGER_LOCK:
            remaining = max(_LEDGER.get(key, 0) - self._held, 0)
            if remaining:
                _LEDGER[key] = remaining
            else:
                _LEDGER.pop(key, None)
            self._held = 0

    @contextmanager
    def budget_scope(self) -> Iterator[None]:
        """Instala este guard como compuerta del proveedor durante una generación.

        Si la generación falla con algo que no es ``AIError`` (cancelación, ``KeyboardInterrupt``,
        un error inesperado) nadie llamará a ``record``. R-02: lo retenido (reservas de peticiones
        que pudieron llegar a la API y costos reales aún sin registrar) se anota como gasto NO
        CONFIRMADO en ``ai_usage_daily`` (modelo ``no_confirmado``) y luego se libera. Si no se
        puede anotar, la reserva se queda retenida (fallo seguro: cuenta en el tope hasta
        reiniciar).
        """
        try:
            with use_gate(self):
                yield
        except AIError:
            raise  # el llamador registra el gasto y luego llama a release_held
        except BaseException:
            self._persist_unconfirmed()
            raise

    def _persist_unconfirmed(self) -> None:
        amount = self._held
        if amount <= 0:
            self.release_held()
            return
        now = self._clock.now()
        meta = GenerationMeta(
            provider="desconocido",
            model=UNCONFIRMED_MODEL,
            prompt_version="",
            prompt_sha256="",
            prompt_text="",
            usage=TokenUsage(),
            cost_micro_usd=amount,
            calls=1,
            stop_reason="error",
            unconfirmed_cost_micro_usd=amount,
        )
        try:
            with Session(self._session.get_bind()) as side:
                CostGuard(side, self._clock, self._settings)._accumulate(
                    UNCONFIRMED_MODEL, meta, now
                )
                side.commit()
        except Exception:
            logger.exception("No se pudo anotar el gasto de IA no confirmado; queda retenido")
            return
        logger.warning(
            "Gasto de IA no confirmado anotado de forma conservadora",
            extra={"costo_micro_usd": amount},
        )
        self.release_held()

    def _notify_once(self, suffix: str, level: NotificationLevel, title: str) -> None:
        month = self._month_start().strftime("%Y-%m")
        entity_id = f"{month}:{suffix}"
        exists = self._session.scalar(
            select(Notification.id).where(
                Notification.entity_type == BUDGET_ENTITY, Notification.entity_id == entity_id
            )
        )
        if exists is not None:
            return
        cap_usd = self.monthly_cap_micro() / MICRO
        spent_usd = self.month_spent_micro() / MICRO
        create_notification(
            self._session,
            self._clock,
            level=level,
            title=title,
            message=(
                f"Gasto de IA del mes: USD {spent_usd:.2f} de un tope de USD {cap_usd:.2f}. "
                "Las publicaciones con texto ya validado siguen; no se generan textos nuevos "
                "al llegar al 100 %."
            ),
            entity_type=BUDGET_ENTITY,
            entity_id=entity_id,
        )

    # -- registro ----------------------------------------------------------------------------
    def record(
        self,
        *,
        purpose: str,
        meta: GenerationMeta,
        status: AIGenerationStatus,
        response: str | None = None,
        commercial_data: dict[str, Any] | None = None,
        validation_errors: list[str] | None = None,
        post_id: int | None = None,
        accumulate: bool = True,
    ) -> AIGeneration:
        now = self._clock.now()
        usage = meta.usage
        trace = {
            "prompt_sha256": meta.prompt_sha256,
            "prompt_version": meta.prompt_version,
            "proveedor": meta.provider,
            "simulado": meta.simulated,
            "llamadas": meta.calls,
            "stop_reason": meta.stop_reason,
            "fallback_usado": meta.fallback_used,
            "request_id": meta.request_id,
            "tokens_cache_lectura": usage.cache_read_tokens,
            "tokens_cache_escritura": usage.cache_creation_tokens,
            "costo_no_confirmado_micro_usd": meta.unconfirmed_cost_micro_usd,
        }
        row = AIGeneration(
            post_id=post_id,
            purpose=purpose,
            model="SIMULADO" if meta.simulated else meta.model,
            prompt=redact_bounded(meta.prompt_text),
            commercial_data={"datos": commercial_data or {}, "trazabilidad": trace},
            response=redact_bounded(response) if response is not None else None,
            status=status,
            validation_errors=validation_errors or None,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_micro_usd=meta.cost_micro_usd,
            created_at=now,
            updated_at=now,
        )
        self._session.add(row)
        if accumulate:
            self._accumulate(row.model, meta, now)
        self._session.flush()
        if meta.cost_micro_usd:
            self._warn_if_needed()
        return row

    def _accumulate(self, model: str, meta: GenerationMeta, now: datetime) -> None:
        day = to_local(now).date()
        where = (AIUsageDaily.day == day, AIUsageDaily.model == model)
        if self._session.scalar(select(AIUsageDaily.id).where(*where)) is None:
            try:
                with self._session.begin_nested():
                    self._session.add(
                        AIUsageDaily(
                            day=day,
                            model=model,
                            requests=0,
                            input_tokens=0,
                            output_tokens=0,
                            cost_micro_usd=0,
                            created_at=now,
                            updated_at=now,
                        )
                    )
            except IntegrityError:
                pass  # otra sesión la creó a la vez
        # UPDATE atómico en SQL (sin leer-modificar-escribir): no se pierde gasto concurrente.
        self._session.execute(
            update(AIUsageDaily)
            .where(*where)
            .values(
                requests=AIUsageDaily.requests + max(meta.calls, 1),
                input_tokens=AIUsageDaily.input_tokens + meta.usage.input_tokens,
                output_tokens=AIUsageDaily.output_tokens + meta.usage.output_tokens,
                cost_micro_usd=AIUsageDaily.cost_micro_usd + meta.cost_micro_usd,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        self._session.flush()

    def _warn_if_needed(self) -> None:
        cap = self.monthly_cap_micro()
        spent = self.month_spent_micro()
        if cap and spent >= cap * WARNING_FRACTION:
            self._notify_once("80", NotificationLevel.ADVERTENCIA, "Gasto de IA al 80 % del tope")
        if spent >= cap:
            self._notify_once("100", NotificationLevel.ERROR, "Tope mensual de IA alcanzado")
