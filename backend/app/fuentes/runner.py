"""Lectura diaria y «Leer ahora» de las fuentes autorizadas (ADR-025 §7 y §8).

Una sola lectura a la vez (``threading.Lock``). Cada fuente y cada publicación se procesan dentro
de su propio ``try/except``: ningún error tumba el scheduler. Antes de gastar nada se hacen las
comprobaciones gratuitas (automatización, Drive, conexión, presupuesto). Cada llamada de pago
reserva su costo ANTES de salir y se hace con un solo intento.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.automation.db import write_session
from app.core.clock import Clock, to_local
from app.fuentes import constants as k
from app.fuentes.budget import ReadBudget
from app.fuentes.parsers import SourcePost
from app.fuentes.pipeline import PiecePipeline
from app.fuentes.provider import (
    CONEXION_INACTIVA,
    OK,
    SALDO_AGOTADO,
    ListResult,
    ScrapeCreatorsReader,
    tool_for,
)
from app.fuentes.repository import FuentesConfig, FuentesRepository, load_config
from app.fuentes.service import FuenteService
from app.fuentes.status import ConnectionStatus
from app.integrations.composio.errors import (
    ComposioAccountError,
    ComposioBalanceError,
    ComposioError,
    ComposioNotConfiguredError,
    ComposioNotSentError,
    ComposioRejectedError,
    ComposioToolObsoleteError,
    UnsafeArgumentsError,
)
from app.models.enums import NotificationLevel
from app.models.fuentes import FuenteAutorizada, FuentePublicacion
from app.services.notification_service import create_notification_once

logger = logging.getLogger(__name__)
RunAsync = Callable[[Coroutine[Any, Any, ListResult]], ListResult]


@dataclass
class RunSummary:
    ran: bool = False
    reason: str | None = None
    sources_read: int = 0
    pieces_queued: int = 0
    pieces_handled: int = 0
    stopped: bool = False
    errors: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _SourceInfo:
    id: int
    red: str
    identificador: str
    importar_desde: datetime
    errores_seguidos: int


class FuentesRunner:
    def __init__(
        self,
        *,
        factory: sessionmaker[Session],
        clock: Clock,
        reader: ScrapeCreatorsReader,
        status: ConnectionStatus,
        budget: ReadBudget,
        pipeline: PiecePipeline,
        service: FuenteService,
        run: RunAsync,
        automation_paused: Callable[[], bool] = lambda: False,
    ) -> None:
        self._factory = factory
        self._clock = clock
        self._reader = reader
        self._status = status
        self._budget = budget
        self._pipeline = pipeline
        self._service = service
        self._run = run
        self._automation_paused = automation_paused
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._lock.locked()

    # ================================================================== puntos de entrada
    def run_daily(self) -> RunSummary:
        return self._execute(k.READ_PROGRAMMED, None)

    def run_manual(self, fuente_id: int) -> RunSummary:
        return self._execute(k.READ_MANUAL, fuente_id)

    def _execute(self, origin: str, only: int | None) -> RunSummary:
        if not self._lock.acquire(blocking=False):
            return RunSummary(ran=False, reason="lectura_en_curso")
        try:
            return self._run_locked(origin, only)
        except Exception:
            logger.exception("Fuentes: falló la lectura")
            return RunSummary(ran=True, stopped=True, errors=["inesperado"])
        finally:
            self._lock.release()

    # ================================================================== lectura
    def _run_locked(self, origin: str, only: int | None) -> RunSummary:
        summary = RunSummary(ran=True)
        if origin == k.READ_MANUAL and only is not None:
            blocked = self._manual_gate(only)  # los topes se revalidan DENTRO del candado
            if blocked is not None:
                summary.stopped = True
                summary.reason = blocked
                return summary
        gate = self._preflight()
        if gate is not None:
            summary.stopped = True
            summary.reason = gate
            return summary
        with self._factory() as session:
            config = load_config(session)
            sources = [
                _SourceInfo(s.id, s.red, s.identificador, s.importar_desde, s.errores_seguidos)
                for s in FuentesRepository(session).active_sources()
                if only is None or s.id == only
            ]
        account_id = self._status.peek().account_id
        taken: list[datetime] = []
        remaining = config.max_piezas_por_dia
        for source in sources:
            if remaining <= 0 and origin == k.READ_PROGRAMMED:
                break
            try:
                stop = self._read_source(
                    source, account_id, origin, config, taken, summary, remaining
                )
            except Exception:
                logger.exception("Fuentes: error leyendo una fuente")
                summary.errors.append("fuente")
                continue
            remaining = max(0, config.max_piezas_por_dia - summary.pieces_handled)
            if stop:
                summary.stopped = True
                break
        self._resume(taken, summary)
        self._housekeeping()
        if summary.pieces_queued:
            self._notify(
                NotificationLevel.INFO,
                "Piezas de fuentes autorizadas por aprobar",
                f"{summary.pieces_queued} piezas de fuentes autorizadas esperan su aprobación.",
                "cierre",
            )
        return summary

    def _manual_gate(self, fuente_id: int) -> str | None:
        """Topes de «Leer ahora»: 6 h desde la última lectura de la fuente y 5 manuales al día."""
        now = self._clock.now()
        day_start = to_local(now).replace(hour=0, minute=0, second=0, microsecond=0)
        with self._factory() as session:
            repo = FuentesRepository(session)
            row = repo.get(fuente_id)
            if row is None or row.estado != k.SOURCE_ACTIVE:
                return "fuente_no_activa"
            last = row.ultima_lectura_en
            if last is not None and now - last < timedelta(hours=k.MANUAL_MIN_HOURS):
                return "demasiado_pronto"
            if repo.manual_reads_since(day_start) >= k.MANUAL_MAX_PER_DAY:
                return "tope_diario_manual"
        return None

    def _preflight(self) -> str | None:
        """Comprobaciones sin gasto. Devuelve el motivo de aborto o ``None``."""
        if self._automation_paused():
            return "automatizacion_en_pausa"
        state = self._status.get()
        if state.estado != OK:
            self._notify(
                NotificationLevel.ADVERTENCIA,
                "Fuentes autorizadas: no se pudo leer",
                state.mensaje,
                f"estado-{state.estado}",
            )
            return state.estado.lower()
        budget = self._budget.status()
        if budget.pausado:
            self._notify(
                NotificationLevel.ADVERTENCIA,
                "Fuentes autorizadas: presupuesto en pausa",
                "El presupuesto de lecturas del mes se alcanzó; se retoma el mes siguiente o al "
                "subir el presupuesto.",
                "presupuesto-pausa",
            )
            return "presupuesto_en_pausa"
        return None

    # ------------------------------------------------------------------ una fuente
    def _read_source(
        self,
        source: _SourceInfo,
        account_id: str | None,
        origin: str,
        config: FuentesConfig,
        taken: list[datetime],
        summary: RunSummary,
        remaining: int,
    ) -> bool:
        """Lee y procesa una fuente. Devuelve ``True`` si hay que detener toda la lectura."""
        if account_id is None:
            return True
        reservation = self._budget.reserve(source.id, tool_for(source.red), origin)
        if not reservation.ok:
            self._notify(
                NotificationLevel.ADVERTENCIA,
                "Fuentes autorizadas: presupuesto en pausa",
                "Se alcanzó el presupuesto mensual de lecturas; la lectura queda en pausa.",
                "presupuesto-pausa",
            )
            return True
        if reservation.warn_80:
            self._notify(
                NotificationLevel.ADVERTENCIA,
                "Fuentes autorizadas: 80 % del presupuesto",
                "Ya se gastó el 80 % del presupuesto mensual de lecturas.",
                f"presupuesto-80-{self._clock.now():%Y-%m}",
            )
        reading_id = reservation.reading_id
        assert reading_id is not None  # noqa: S101 (ok => hay fila)
        try:
            result = self._run(
                self._reader.list_posts(account_id, source.red, source.identificador)
            )
        except ComposioError as exc:
            return self._handle_error(exc, source, reading_id)
        summary.sources_read += 1
        if result.posts is None:
            self._budget.close(reading_id, "ERROR", items=0, log_id=result.log_id)
            self._record_read(source.id, error="formato_cambiado")
            self._notify(
                NotificationLevel.ADVERTENCIA,
                "Fuentes autorizadas: el formato del proveedor cambió",
                "ScrapeCreators devolvió un formato que la app no reconoce; hay que revisarlo.",
                "formato",
            )
            return False
        self._budget.close(reading_id, "OK", items=result.items_received, log_id=result.log_id)
        self._record_read(source.id, error=None)
        self._ingest_and_process(source, result.posts, config, taken, summary, remaining)
        return False

    def _handle_error(self, exc: ComposioError, source: _SourceInfo, reading_id: int) -> bool:
        if isinstance(exc, ComposioNotConfiguredError | ComposioNotSentError):
            self._budget.close(reading_id, "SIN_CONEXION", refund=True)
            self._record_read(source.id, error="sin_conexion")
            return True
        if isinstance(exc, UnsafeArgumentsError):
            logger.critical("Fuentes: argumentos no permitidos; no se envió nada a Composio")
            self._budget.close(reading_id, "ERROR", refund=True)
            return False
        self._budget.close(reading_id, "ERROR")
        if isinstance(exc, ComposioAccountError):
            self._status.set_override(CONEXION_INACTIVA)
            self._notify(
                NotificationLevel.ADVERTENCIA,
                "Fuentes autorizadas: conexión inactiva",
                "La conexión de ScrapeCreators no está activa: reconéctela en Composio.",
                "conexion",
            )
            return True
        if isinstance(exc, ComposioBalanceError):
            self._status.set_override(SALDO_AGOTADO)
            self._budget.pause_month()
            self._notify(
                NotificationLevel.ADVERTENCIA,
                "Fuentes autorizadas: saldo agotado",
                "Se agotó el saldo de ScrapeCreators; la lectura queda en pausa este mes.",
                "saldo",
            )
            return True
        if isinstance(exc, ComposioToolObsoleteError):
            self._notify(
                NotificationLevel.ADVERTENCIA,
                "Fuentes autorizadas: herramienta obsoleta",
                "Hay que actualizar la versión del toolkit de ScrapeCreators.",
                "version",
            )
            return True
        if isinstance(exc, ComposioRejectedError):
            self._register_failure(source)
            return False
        # Limitación de tasa, no disponible o ambiguo: el costo cuenta y no se reintenta hoy.
        self._record_read(source.id, error="proveedor")
        return False

    # ------------------------------------------------------------------ registro de resultados
    def _record_read(self, fuente_id: int, *, error: str | None) -> None:
        with write_session(self._factory) as session:
            row = session.get(FuenteAutorizada, fuente_id)
            if row is None:
                return
            row.ultima_lectura_en = self._clock.now()
            row.ultimo_error_codigo = error
            if error is None:
                row.errores_seguidos = 0

    def _register_failure(self, source: _SourceInfo) -> None:
        with write_session(self._factory) as session:
            row = session.get(FuenteAutorizada, source.id)
            if row is None:
                return
            row.ultima_lectura_en = self._clock.now()
            row.ultimo_error_codigo = "cuenta_no_disponible"
            row.errores_seguidos += 1
            reached = row.errores_seguidos >= k.MAX_ERRORS_BEFORE_PAUSE
        if reached:
            self._service.pause_automatically(
                source.id, "La cuenta no se pudo leer 3 veces seguidas (¿privada o inexistente?)"
            )
            self._notify(
                NotificationLevel.ADVERTENCIA,
                "Fuentes autorizadas: fuente pausada",
                "Una fuente se pausó porque no se pudo leer 3 veces seguidas.",
                f"fuente-{source.id}",
            )

    # ------------------------------------------------------------------ deduplicación y proceso
    def _ingest_and_process(
        self,
        source: _SourceInfo,
        posts: list[SourcePost],
        config: FuentesConfig,
        taken: list[datetime],
        summary: RunSummary,
        remaining: int,
    ) -> None:
        candidates: list[tuple[int, SourcePost]] = []
        now = self._clock.now()
        with write_session(self._factory) as session:
            repo = FuentesRepository(session)
            for post in posts:
                existing = repo.publication_by_origin(source.red, post.id_origen)
                if existing is not None:
                    if existing.fuente_id == source.id and self._retryable(existing):
                        candidates.append((existing.id, post))
                    continue
                old = post.fecha is None or post.fecha < source.importar_desde
                row = FuentePublicacion(
                    fuente_id=source.id,
                    red=source.red,
                    id_origen=post.id_origen,
                    publicada_en_origen=post.fecha,
                    tipo=post.tipo,
                    num_elementos=len(post.media),
                    texto_origen=None if old else (post.texto or None),
                    estado=k.PUB_OLD if old else k.PUB_DETECTED,
                    intentos=0,
                    created_at=now,
                    updated_at=now,
                )
                if repo.add_publication(row) and not old:
                    candidates.append((row.id, post))
        by_date = sorted(
            candidates,
            key=lambda c: c[1].fecha or datetime.min.replace(tzinfo=self._clock.now().tzinfo),
            reverse=True,
        )
        budget_left = min(config.max_items_por_fuente, remaining)
        for pub_id, post in by_date[:budget_left]:
            summary.pieces_handled += 1
            if self._pipeline.process(pub_id, post, taken) == k.PUB_QUEUED:
                summary.pieces_queued += 1

    @staticmethod
    def _retryable(pub: FuentePublicacion) -> bool:
        if pub.estado == k.PUB_DETECTED:
            return True
        since = (pub.meta or {}).get("desde")
        return (
            pub.estado == k.PUB_ERROR
            and since in (None, k.PUB_DETECTED)
            and pub.intentos < k.MAX_PIECE_ATTEMPTS
        )

    def _resume(self, taken: list[datetime], summary: RunSummary) -> None:
        with self._factory() as session:
            ids = [p.id for p in FuentesRepository(session).resumable(self._clock.now())]
        for pub_id in ids:
            try:
                if self._pipeline.process(pub_id, None, taken) == k.PUB_QUEUED:
                    summary.pieces_queued += 1
            except Exception:
                logger.exception("Fuentes: error reanudando una pieza")

    def _housekeeping(self) -> None:
        try:
            with write_session(self._factory) as session:
                repo = FuentesRepository(session)
                now = self._clock.now()
                repo.expire_detected(now)
                repo.purge_old_texts(now)
        except Exception:
            logger.exception("Fuentes: falló la limpieza")

    # ------------------------------------------------------------------ avisos
    def _notify(self, level: NotificationLevel, title: str, message: str, key: str) -> None:
        """Aviso sin repetir: una vez por día y por motivo."""
        day = to_local(self._clock.now()).strftime("%Y-%m-%d")
        try:
            with write_session(self._factory) as session:
                create_notification_once(
                    session,
                    self._clock,
                    level=level,
                    title=title,
                    message=message,
                    entity_type="fuentes",
                    entity_id=f"{key}-{day}"[:100],
                )
        except Exception:
            logger.exception("Fuentes: no se pudo crear un aviso")


def next_daily_run(now: datetime, hour: int = 6, minute: int = 30) -> datetime:
    """Próxima lectura programada (hora local de Bogotá), sin jitter."""
    local = to_local(now)
    candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=1)
    return candidate
