"""Ensamblado del motor de IA para ``create_app`` (mantiene ``main.py`` mínimo).

* ``SwitchingTextProvider``: en CADA llamada usa Claude si ``modo_real`` está activo y hay clave
  en el SecretStore; si no, el proveedor SIMULADO. Así cambiar el modo o guardar la clave no
  exige reiniciar.
* ``build_copy_service_factory``: ``CopyService`` por sesión de BD, con la pausa automática del
  motor de automatización como ``on_pause``.
* ``build_copy_revalidator``: el validador determinista como ``Revalidator`` (T-44).
"""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.ai.claude_provider import API_KEY_SECRET, ClaudeProvider
from app.ai.costs import CostGuard
from app.ai.models import AnalysisInput, AnalysisResult, AuthorizedFacts, CopyContext, CopyResult
from app.ai.ports import TextProvider
from app.ai.revalidator import CopyRevalidator, DbFactsProvider
from app.ai.service import CopyService
from app.ai.simulated import SimulatedTextProvider
from app.ai.validators import CopyValidator
from app.core.clock import Clock
from app.core.secrets import InMemorySecretStore, SecretStore
from app.schemas.settings import IaConfig
from app.services.settings_service import SettingsService


def load_ia_config(factory: sessionmaker[Session], clock: Clock) -> IaConfig:
    with factory() as session:
        return IaConfig.model_validate(SettingsService(session, clock).get("ia"))


class SwitchingTextProvider:
    """Claude con modo real y clave presente; SIMULADO en cualquier otro caso."""

    def __init__(
        self,
        secrets: SecretStore | None,
        settings: Callable[[], IaConfig],
        real_mode: Callable[[], bool],
        *,
        claude: TextProvider | None = None,
        simulated: TextProvider | None = None,
    ) -> None:
        self._secrets = secrets
        self._real_mode = real_mode
        self._claude: TextProvider = claude or ClaudeProvider(
            secrets or InMemorySecretStore(), settings
        )
        self._simulated: TextProvider = simulated or SimulatedTextProvider()

    def _current(self) -> TextProvider:
        try:
            use_claude = (
                self._secrets is not None
                and self._real_mode()
                and bool(self._secrets.get(API_KEY_SECRET))
            )
        except Exception:
            use_claude = False  # ante la duda, nunca se gasta dinero: simulador
        return self._claude if use_claude else self._simulated

    @property
    def is_simulated(self) -> bool:
        return self._current().is_simulated

    def generate_copy(self, context: CopyContext) -> CopyResult:
        return self._current().generate_copy(context)

    def analyze(self, data: AnalysisInput) -> AnalysisResult:
        return self._current().analyze(data)


def build_copy_service_factory(
    provider: TextProvider,
    clock: Clock,
    settings: Callable[[], IaConfig],
    on_pause: Callable[[str], None],
) -> Callable[[Session], CopyService]:
    def make(session: Session) -> CopyService:
        return CopyService(
            provider,
            CopyValidator(clock),
            CostGuard(session, clock, settings),
            session,
            clock,
            on_pause=on_pause,
        )

    return make


def build_copy_revalidator(
    clock: Clock,
    base_facts: AuthorizedFacts | Callable[[], AuthorizedFacts] | None = None,
) -> CopyRevalidator:
    """``base_facts`` vacío por defecto: sin datos autorizados no se acepta ninguna cifra."""
    return CopyRevalidator(CopyValidator(clock), DbFactsProvider(base_facts or AuthorizedFacts()))
