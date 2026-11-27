"""Adaptadores síncronos que conectan los módulos ya probados entre sí (P-16, P-21, P-26).

Cada uno envuelve a un módulo existente SIN modificarlo:

* ``DriveMediaSource``: ``MediaSourcePort`` del planificador sobre ``DriveDownloader`` (async).
* ``SyncCampaignFolders``: ``CampaignFolderPort`` síncrono sobre ``DriveCampaignFolders.ensure``.
* ``RegisteringAdapter``: ``MediaAdapterPort`` que persiste cada copia adaptada (``media_store``).
* ``db_facts_provider``: ``FactsProvider`` con los datos de la versión APROBADA del documento.
* ``ComposioMetricsAdapter``: ``MetricsSource`` de analítica sobre ``ComposioMetricsSource``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.ai.models import AuthorizedFacts
from app.analytics.domain import MetricsReading, MetricsUnavailableError, PostRef
from app.analytics.ports import MetricsSource
from app.core.real_mode import RealModeFn
from app.integrations.composio.metrics import ComposioMetricsSource
from app.integrations.composio.metrics import MetricsUnavailableError as ComposioUnavailable
from app.integrations.composio.metrics import PostRef as ComposioPostRef
from app.integrations.composio.runtime import run_sync
from app.integrations.google.runtime import GoogleRuntime
from app.media.results import AdaptationResult
from app.media.workdir import WorkDir
from app.models.enums import Platform
from app.planning.ports import MediaAdapterPort
from app.services.campaign_folders import CampaignFolderRef, month_path
from app.services.drive_campaign_folders import DriveCampaignFolders
from app.services.drive_download import DriveDownloader
from app.services.master_doc_facts import load_authorized_facts
from app.wiring.media_store import AdaptedMediaStore

logger = logging.getLogger(__name__)


class DriveMediaSource:
    """Descarga de Drive a ``<datos>/tmp/fuentes`` (límites y MD5 de DriveDownloader)."""

    def __init__(self, runtime: GoogleRuntime, workdir: WorkDir) -> None:
        self._downloader = DriveDownloader(runtime)
        self._workdir = workdir

    def fetch(self, drive_file_id: str) -> Path | None:
        try:
            downloaded = run_sync(self._downloader.download(drive_file_id, self._workdir))
        except Exception as exc:
            # Sin detalles de Google en el log: solo la clase del error.
            logger.warning(
                "Drive: no se pudo descargar un archivo", extra={"tipo": type(exc).__name__}
            )
            return None
        return downloaded.path


class SyncCampaignFolders:
    """``CampaignFolderPort`` síncrono: crea ``Campañas/AAAA/MM - Mes`` en Drive."""

    def __init__(self, runtime: GoogleRuntime) -> None:
        self._folders = DriveCampaignFolders(runtime)

    def ensure(self, year: int, month: int) -> CampaignFolderRef | None:
        try:
            folder = run_sync(self._folders.ensure(year, month))
        except Exception as exc:
            logger.warning(
                "Drive: no se pudo crear la carpeta de la campaña",
                extra={"tipo": type(exc).__name__},
            )
            return None
        return CampaignFolderRef(
            path=folder.path or month_path(year, month), folder_id=folder.folder_id
        )


class RegisteringAdapter:
    """Adapta con el ``MediaAdapter`` real y deja la copia registrada y persistente."""

    def __init__(self, inner: MediaAdapterPort, store: AdaptedMediaStore) -> None:
        self._inner = inner
        self._store = store

    def adapt(
        self, source: Path, profile: str, *, original_name: str | None = None
    ) -> AdaptationResult:
        return self._store.register(self._inner.adapt(source, profile, original_name=original_name))


def db_facts_provider(factory: sessionmaker[Session]) -> Callable[[], AuthorizedFacts]:
    """Datos de la versión APROBADA del documento maestro (vacíos ante cualquier fallo)."""

    def provider() -> AuthorizedFacts:
        try:
            with factory() as session:
                return load_authorized_facts(session)
        except Exception:
            logger.warning("No se pudieron leer los datos autorizados; se usan vacíos")
            return AuthorizedFacts()

    return provider


class ComposioMetricsAdapter:
    """``MetricsSource`` de analítica sobre ``ComposioMetricsSource`` (FB e IG)."""

    is_simulated = False

    def __init__(self, source: ComposioMetricsSource) -> None:
        self._source = source

    def fetch(self, post_ref: PostRef) -> MetricsReading:
        try:
            metrics = self._source.fetch(
                ComposioPostRef(platform=post_ref.platform, external_id=post_ref.external_id)
            )
        except ComposioUnavailable as exc:
            raise MetricsUnavailableError(str(exc)) from exc
        values: dict[str, float | None] = {
            "reach": _num(metrics.reach),
            "views": _num(metrics.views),
            "saves": _num(metrics.saves),
            "comments": _num(metrics.comments),
            "shares": _num(metrics.shares),
            "interactions": _num(
                metrics.total_interactions
                if metrics.total_interactions is not None
                else _sum(metrics.likes, metrics.comments, metrics.shares, metrics.saves)
            ),
        }
        return MetricsReading(values=values, simulated=False)


class ModeAwareMetricsSource:
    """Con ``modo_real`` apagado SIEMPRE el simulador (T-43): nunca se llama a Composio."""

    def __init__(
        self, real_mode: RealModeFn, real: MetricsSource, simulated: MetricsSource
    ) -> None:
        self._real_mode = real_mode
        self._real = real
        self._simulated = simulated

    def _current(self, platform: Platform | None = None) -> MetricsSource:
        try:
            return self._real if self._real_mode(platform) else self._simulated
        except Exception:
            return self._simulated  # fallo seguro

    @property
    def is_simulated(self) -> bool:
        return self._current().is_simulated

    def fetch(self, post_ref: PostRef) -> MetricsReading:
        return self._current(post_ref.platform).fetch(post_ref)


def _num(value: int | None) -> float | None:
    return None if value is None else float(value)


def _sum(*parts: int | None) -> int | None:
    known = [p for p in parts if p is not None]
    return sum(known) if known else None
