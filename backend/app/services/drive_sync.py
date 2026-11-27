"""Sincronización del inventario de Drive hacia ``media_files`` (Fase 3, secciones 5 del prompt).

- Barrido completo (primera vez o cuando cambia la estructura de carpetas) y sondeo incremental
  con ``changes.getStartPageToken`` + ``changes.list`` (sin webhooks: no hay URL pública).
- Nuevos, cambiados (``md5Checksum``/``modifiedTime``), eliminados o inaccesibles (se MARCAN como
  ``ELIMINADO_EN_DRIVE``; nunca se borra la fila), sin duplicados (``fileId`` único + md5).
- Categoría según la carpeta de primer nivel; el mapeo es configurable (``category_map``).
- Solo se actúa sobre descendientes de la carpeta raíz configurada (T-21).
- Los nombres de Drive se guardan saneados (NFC, sin control/bidi, <= 255) y NUNCA se usan como
  ruta (T-26, F3-08).
"""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Literal

from app.core.errors import AppError, ConflictError
from app.integrations.google.api import Change, DriveItem, GoogleApi
from app.integrations.google.constants import (
    IMAGE_MIMES,
    KEY_CATEGORY_MAP,
    KEY_DRIVE_SYNC,
    MAX_FILES_PER_CYCLE,
    SCOPE_DRIVE_READONLY,
    VIDEO_MIMES,
)
from app.integrations.google.errors import (
    GoogleApiError,
    GoogleNotConnectedError,
    GoogleReauthRequiredError,
    RootNotConfiguredError,
)
from app.integrations.google.runtime import GoogleRuntime
from app.media.limits import MediaLimits
from app.media.workdir import sanitize_display_name
from app.models.content import ContentCategory, MediaFile
from app.models.enums import MediaStatus, MediaType
from app.repositories.drive_inventory_repository import DriveInventoryRepository
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.drive_tree import DriveTree, FolderNode, is_assisted_folder

logger = logging.getLogger(__name__)

Kind = Literal["image", "video"]

#: Alias por defecto carpeta -> categoría (el mapeo del dueño tiene prioridad).
DEFAULT_CATEGORY_ALIASES: dict[str, str] = {
    "bordados": "bordados",
    "estampados": "estampados",
    "dotaciones": "dotaciones",
    "camisas_y_polos": "camisas_polos",
    "camisas_polos": "camisas_polos",
    "otros_productos": "otros_productos",
    "promociones": "promociones",
    "campanas_especiales": "campanas_especiales",
    "campanas": "campanas",
}
_SLUG = re.compile(r"^[a-z0-9_]{1,50}$")


class SyncBusyError(ConflictError):
    code = "sincronizacion_en_curso"
    message = "Ya hay una sincronización de Drive en curso."


@dataclass
class SyncResult:
    modo: str = "completa"
    revisados: int = 0
    nuevos: int = 0
    cambiados: int = 0
    sin_cambios: int = 0
    eliminados: int = 0
    duplicados: int = 0
    ignorados: int = 0
    no_aptos: int = 0
    parcial: bool = False
    aviso: str | None = None


# ===================================================================================== helpers
def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def derive_category(folder_name: str, category_map: dict[str, str]) -> tuple[str, str]:
    """``(slug, nombre)`` de la categoría según la carpeta de primer nivel.

    ``01_Bordados`` -> ``bordados``. El mapeo configurable acepta el nombre exacto de la carpeta
    o su forma normalizada.
    """
    clean = sanitize_display_name(folder_name)
    stripped = re.sub(r"^\s*\d+\s*[_\-.]*\s*", "", clean) or clean
    key = re.sub(r"[^a-z0-9]+", "_", fold(stripped)).strip("_") or "sin_categoria"
    mapped = category_map.get(clean) or category_map.get(key) or DEFAULT_CATEGORY_ALIASES.get(key)
    slug = mapped if mapped and _SLUG.match(mapped) else key[:50]
    display = stripped.replace("_", " ").strip() or slug
    return slug, display[:100]


def classify(item: DriveItem) -> Kind | None:
    """Imagen o video compatible por ``mimeType``; todo lo demás se ignora (T-32)."""
    if item.mime in IMAGE_MIMES:
        return "image"
    if item.mime in VIDEO_MIMES:
        return "video"
    return None


def unfit_reason(item: DriveItem, kind: Kind, limits: MediaLimits) -> str | None:
    """Motivo por el que un archivo compatible no es apto (límites ANTES de descargar, T-29)."""
    if kind == "image":
        if item.size is not None and item.size > limits.max_image_bytes:
            return "tamano"
        if item.width and item.height:
            if item.width * item.height > limits.max_pixels:
                return "resolucion"
            if min(item.width, item.height) < limits.min_side_px:
                return "resolucion"
        return None
    if item.size is not None and item.size > limits.max_video_bytes:
        return "tamano"
    if item.duration_s is not None and item.duration_s > limits.max_duration_s:
        return "duracion"
    if item.width and item.height and max(item.width, item.height) > limits.max_video_side_px:
        return "resolucion"
    return None


def _safe_name(name: str) -> str:
    return sanitize_display_name(name.replace("/", "-").replace("\\", "-"))


@dataclass
class _Ctx:
    repo: DriveInventoryRepository
    tree: DriveTree
    rows: dict[str, MediaFile]
    full: bool
    category_map: dict[str, str]
    limits: MediaLimits
    result: SyncResult
    claimed: dict[str, str]
    categories: dict[str, int | None]


# ======================================================================================= servicio
class DriveSyncService:
    def __init__(self, runtime: GoogleRuntime) -> None:
        self._rt = runtime

    # -- estado visible (GET /api/drive/status) --------------------------------------------
    def status(self) -> dict[str, Any]:
        with self._rt.session_factory() as session:
            state = GoogleStateRepository(session).get(KEY_DRIVE_SYNC)
        running = self._rt.sync_lock.locked()
        out: dict[str, Any] = {
            "ultima_sincronizacion": state.get("ultima_sincronizacion"),
            "sincronizando": running,
        }
        progress = state.get("progreso")
        if running and isinstance(progress, dict):
            out["progreso"] = {
                "revisados": int(progress.get("revisados", 0)),
                "total": int(progress.get("total", 0)),
            }
        return out

    def last_result(self) -> dict[str, Any]:
        with self._rt.session_factory() as session:
            return dict(GoogleStateRepository(session).get(KEY_DRIVE_SYNC))

    def _write_state(self, **changes: Any) -> None:
        with self._rt.session_factory() as session:
            GoogleStateRepository(session).update(KEY_DRIVE_SYNC, **changes)
            session.commit()

    # -- entrada principal -----------------------------------------------------------------
    async def sync(self, *, force_full: bool = False, actor: str = "sistema") -> SyncResult:
        self._rt.auth.require_scope(SCOPE_DRIVE_READONLY)
        with self._rt.session_factory() as session:
            DriveTree.load(GoogleStateRepository(session)).require_root()
        if not self._rt.sync_lock.acquire(blocking=False):
            raise SyncBusyError()
        try:
            self._write_state(progreso={"revisados": 0, "total": 0}, error=None)
            async with self._rt.open_http() as http:
                api = GoogleApi(http, self._rt.auth, self._rt.sleep)
                with self._rt.session_factory() as session:
                    token = (
                        GoogleStateRepository(session).get(KEY_DRIVE_SYNC).get("start_page_token")
                    )
                if force_full or not isinstance(token, str):
                    result = await self._full(api)
                else:
                    try:
                        result = await self._incremental(api, token)
                    except (GoogleApiError, AppError) as exc:
                        if isinstance(exc, GoogleReauthRequiredError | GoogleNotConnectedError):
                            raise
                        logger.warning("Drive: sondeo incremental falló; se hace barrido completo")
                        result = await self._full(api)
            self._finish(result, actor)
            return result
        except AppError as exc:
            self._write_state(error=exc.message)
            raise
        finally:
            self._rt.sync_lock.release()

    def _finish(self, result: SyncResult, actor: str) -> None:
        now = self._rt.clock.now()
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            repo.update(
                KEY_DRIVE_SYNC,
                ultima_sincronizacion=now.isoformat(),
                ultimo_resultado=asdict(result),
                error=None,
            )
            self._rt.audit(
                session,
                actor=actor,
                action="drive.sync",
                entity_type="drive",
                entity_id=None,
                payload=asdict(result),
            )
            session.commit()

    def run_poll_job(self) -> SyncResult | None:
        """Función SÍNCRONA para el scheduler (``BackgroundScheduler``). Nunca lanza."""
        try:
            return asyncio.run(self.sync(actor="sistema"))
        except SyncBusyError:
            return None
        except (RootNotConfiguredError, GoogleNotConnectedError, GoogleReauthRequiredError):
            return None  # nada que hacer (o ya se avisó al dueño)
        except Exception:
            logger.exception("Drive: falló el sondeo periódico")
            return None

    # -- barrido completo ------------------------------------------------------------------
    async def _full(self, api: GoogleApi) -> SyncResult:
        result = SyncResult(modo="completa")
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            tree_before = DriveTree.load(repo)
            root_id = tree_before.require_root()
            root_name = tree_before.root_name
            category_map = self._category_map(repo)
            previous_total = len(tree_before.files) + len(tree_before.folders)
        start_token = await api.start_page_token()  # ANTES del barrido: no se pierde ningún cambio

        folders: dict[str, FolderNode] = {root_id: FolderNode(root_name, None, "", None)}
        found: list[tuple[DriveItem, str]] = []
        queue = [root_id]
        reviewed = 0
        while queue and not result.parcial:
            parent_id = queue.pop(0)
            async for items, _next in api.iter_children(parent_id):
                for item in items:
                    reviewed += 1
                    if item.is_folder:
                        if item.id in folders:
                            continue  # ciclo o carpeta repetida
                        if is_assisted_folder(item.name, parent_id == root_id):
                            continue  # P-22: "Para WhatsApp"/"Para TikTok" no son contenido
                        parent = folders[parent_id]
                        name = _safe_name(item.name) or "(sin nombre)"
                        path = f"{parent.path}/{name}" if parent.path else name
                        top = item.id if parent_id == root_id else parent.top
                        folders[item.id] = FolderNode(name, parent_id, path, top)
                        queue.append(item.id)
                    else:
                        found.append((item, parent_id))
                self._write_state(
                    progreso={"revisados": reviewed, "total": max(reviewed, previous_total)}
                )
                if reviewed >= MAX_FILES_PER_CYCLE:
                    result.parcial = True
                    result.aviso = "Se alcanzó el máximo de elementos por ciclo; falta revisar."
                    break
        result.revisados = reviewed

        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            inventory = DriveInventoryRepository(session)
            tree = DriveTree.load(repo)
            tree.folders = folders
            tree.files = {}
            rows = inventory.all_by_drive_id()
            ctx = _Ctx(
                repo=inventory,
                tree=tree,
                rows=rows,
                full=True,
                category_map=category_map,
                limits=self._rt.limits,
                result=result,
                claimed={},
                categories={},
            )
            far = 1 << 60
            found.sort(
                key=lambda pair: (
                    rows[pair[0].id].id if pair[0].id in rows else far,
                    pair[0].modified.timestamp() if pair[0].modified else 0.0,
                    pair[0].id,
                )
            )
            seen: set[str] = set()
            for item, parent_id in found:
                seen.add(item.id)
                self._apply(ctx, item, parent_id)
            if not result.parcial:
                self._mark_missing(ctx, seen)
            tree.save(repo)
            if not result.parcial:
                repo.update(KEY_DRIVE_SYNC, start_page_token=start_token)
            session.commit()
        return result

    def _mark_missing(self, ctx: _Ctx, seen: set[str]) -> None:
        """Marca (sin borrar) lo que ya no está o no es accesible tras un barrido COMPLETO."""
        missing = [
            row
            for fid, row in ctx.rows.items()
            if fid not in seen and row.status != MediaStatus.ELIMINADO_EN_DRIVE
        ]
        active_before = sum(1 for r in ctx.rows.values() if r.status == MediaStatus.ACTIVO)
        if not seen and active_before > 5:
            # Barrido vacío con inventario grande: casi seguro un fallo de acceso, no un borrado.
            ctx.result.aviso = "El barrido no encontró archivos; no se marcó nada como eliminado."
            logger.warning("Drive: barrido vacío; se omite el marcado de eliminados")
            return
        for row in missing:
            row.status = MediaStatus.ELIMINADO_EN_DRIVE
            ctx.result.eliminados += 1

    # -- sondeo incremental -----------------------------------------------------------------
    async def _incremental(self, api: GoogleApi, token: str) -> SyncResult:
        result = SyncResult(modo="incremental")
        # Primero TODA la red (sin transacción abierta); después se aplica en una sola escritura.
        changes: list[Change] = []
        page_token: str | None = token
        new_start: str | None = None
        guard = 0
        while page_token is not None and guard < 500:
            guard += 1
            page = await api.list_changes(page_token)
            changes.extend(page.changes)
            if page.new_start_page_token:
                new_start = page.new_start_page_token
            page_token = page.next_page_token
        result.revisados = len(changes)
        need_full = False
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            inventory = DriveInventoryRepository(session)
            tree = DriveTree.load(repo)
            tree.require_root()
            if not tree.folders:
                raise GoogleApiError("Falta el índice de carpetas.")
            ctx = _Ctx(
                repo=inventory,
                tree=tree,
                rows=inventory.all_by_drive_id(),
                full=False,
                category_map=self._category_map(repo),
                limits=self._rt.limits,
                result=result,
                claimed={},
                categories={},
            )
            for change in changes:
                if self._apply_change(ctx, change):
                    need_full = True
                    break
            if not need_full:
                tree.save(repo)
                if new_start:
                    repo.update(KEY_DRIVE_SYNC, start_page_token=new_start)
                session.commit()
        if need_full:
            return await self._full(api)
        return result

    def _apply_change(self, ctx: _Ctx, change: Change) -> bool:
        """Aplica un cambio. True si hace falta un barrido completo (cambió la estructura)."""
        tree = ctx.tree
        item = change.item
        file_id = change.file_id
        gone = change.removed or (item is not None and item.trashed)
        if gone:
            if file_id in tree.folders and file_id != tree.root_id:
                return True
            if file_id in tree.files:
                self._mark_gone(ctx, file_id)
            return False
        if item is None:
            return False
        parent = next((p for p in item.parents if p in tree.folders), None)
        if item.is_folder:
            if (
                item.id not in tree.folders
                and parent is not None
                and is_assisted_folder(item.name, parent == tree.root_id)
            ):
                return False  # P-22: carpeta de paquetes asistidos, fuera del inventario
            return parent is not None or item.id in tree.folders
        if parent is None:
            if item.id in tree.files:
                self._mark_gone(ctx, item.id)  # movido fuera del árbol: inaccesible
            return False
        self._apply(ctx, item, parent)
        return False

    @staticmethod
    def _mark_gone(ctx: _Ctx, file_id: str) -> None:
        row = ctx.rows.get(file_id)
        if row is not None and row.status != MediaStatus.ELIMINADO_EN_DRIVE:
            row.status = MediaStatus.ELIMINADO_EN_DRIVE
            ctx.result.eliminados += 1
        ctx.tree.files.pop(file_id, None)

    # -- un archivo --------------------------------------------------------------------------
    def _apply(self, ctx: _Ctx, item: DriveItem, parent_id: str) -> None:
        result = ctx.result
        kind = classify(item)
        if kind is None:
            result.ignorados += 1
            ctx.tree.files.pop(item.id, None)
            logger.info("Drive: archivo ignorado (tipo no admitido: %s)", item.mime)
            return
        existing = ctx.rows.get(item.id)
        reason = unfit_reason(item, kind, ctx.limits)
        canonical = self._canonical(ctx, item) if reason is None and item.md5 else None
        status = MediaStatus.ACTIVO
        why: str | None = None
        if canonical is not None:
            status, why = MediaStatus.NO_APTO, "duplicado"
        elif reason is not None:
            status, why = MediaStatus.NO_APTO, reason
        entry: dict[str, Any] = {"p": parent_id}
        if why:
            entry["why"] = why
        if canonical:
            entry["dup"] = canonical
        ctx.tree.files[item.id] = entry
        category_id = self._category_id(ctx, parent_id)
        name = _safe_name(item.name) or "(sin nombre)"
        media_type = MediaType.IMAGEN if kind == "image" else MediaType.VIDEO

        if existing is None:
            if canonical is not None:
                result.duplicados += 1
                return
            row = MediaFile(
                drive_file_id=item.id,
                name=name,
                md5=item.md5,
                media_type=media_type,
                mime_type=item.mime,
                size_bytes=item.size,
                width=item.width,
                height=item.height,
                duration_seconds=item.duration_s,
                category_id=category_id,
                status=status,
                drive_modified_at=item.modified,
            )
            ctx.repo.add(row)
            ctx.rows[item.id] = row
            result.nuevos += 1
            if status == MediaStatus.NO_APTO:
                result.no_aptos += 1
            return

        changed = existing.md5 != item.md5 or existing.drive_modified_at != item.modified
        restored = existing.status == MediaStatus.ELIMINADO_EN_DRIVE
        existing.name = name
        existing.md5 = item.md5
        existing.media_type = media_type
        existing.mime_type = item.mime
        existing.size_bytes = item.size
        existing.width = item.width
        existing.height = item.height
        existing.duration_seconds = item.duration_s
        existing.category_id = category_id
        existing.status = status
        existing.drive_modified_at = item.modified
        if canonical is not None:
            result.duplicados += 1
        elif status == MediaStatus.NO_APTO:
            result.no_aptos += 1
        if changed or restored:
            result.cambiados += 1
        else:
            result.sin_cambios += 1

    @staticmethod
    def _canonical(ctx: _Ctx, item: DriveItem) -> str | None:
        """``fileId`` del archivo que ya representa este contenido (md5), si lo hay."""
        if item.md5 is None:
            return None
        if ctx.full:
            owner = ctx.claimed.setdefault(item.md5, item.id)
            return owner if owner != item.id else None
        other = ctx.repo.active_with_md5(item.md5, item.id)
        return other.drive_file_id if other is not None else None

    def _category_id(self, ctx: _Ctx, parent_id: str) -> int | None:
        node = ctx.tree.folders.get(parent_id)
        top = node.top if node else None
        if top is None:
            return None
        if top in ctx.categories:
            return ctx.categories[top]
        top_node = ctx.tree.folders.get(top)
        if top_node is None:
            ctx.categories[top] = None
            return None
        slug, display = derive_category(top_node.name, ctx.category_map)
        category = ctx.repo.category_by_slug(slug)
        if category is None:
            name = display
            if ctx.repo.category_by_name(name) is not None:
                name = f"{display} ({slug})"[:100]
            category = ctx.repo.add_category(
                ContentCategory(name=name, slug=slug, drive_folder_id=top, priority=0, active=True)
            )
        elif category.drive_folder_id is None:
            category.drive_folder_id = top
        ctx.categories[top] = category.id
        return category.id

    @staticmethod
    def _category_map(repo: GoogleStateRepository) -> dict[str, str]:
        raw = repo.get(KEY_CATEGORY_MAP).get("items", {})
        return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
