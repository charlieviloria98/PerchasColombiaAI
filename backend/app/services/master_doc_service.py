"""Documento maestro comercial: lectura, validación, versionado y aprobación (F3-07).

Reglas:
- Se exporta como ``text/plain`` (``files.export``); más de 200 kB de texto => versión inválida.
- Cada lectura distinta queda en ``master_doc_versions`` con su hash SHA-256.
- Si la lectura o la validación fallan, SE CONSERVA la última versión aprobada.
- Cambios sensibles (precios, promociones, condiciones, contacto, restricciones, fabricación)
  respecto de la última versión APROBADA dejan la versión PENDIENTE de aprobación del dueño
  (con diff y notificación). Solo la versión aprobada alimenta ``AuthorizedFacts``.
- Se registra ``lastModifyingUser`` y se avisa si cambian los permisos del documento.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.clock import to_local
from app.core.errors import AppError, ConflictError, ValidationAppError
from app.core.http import BlockedRequestError
from app.integrations.google.api import ExportTooLargeError, GoogleApi, check_id
from app.integrations.google.constants import (
    DOC_MIME,
    EXPORT_HARD_CAP_BYTES,
    KEY_MASTER_DOC,
    MASTER_DOC_MAX_BYTES,
    SCOPE_DRIVE_READONLY,
)
from app.integrations.google.errors import (
    GoogleNotConnectedError,
    GooglePermissionError,
    GoogleReauthRequiredError,
)
from app.integrations.google.runtime import GoogleRuntime
from app.media.workdir import sanitize_display_name
from app.models.content import MasterDocVersion
from app.models.enums import NotificationLevel
from app.repositories.google_state_repository import GoogleStateRepository
from app.repositories.master_doc_repository import MasterDocRepository
from app.services.master_doc_diff import SectionDiff, sensitive_diff
from app.services.master_doc_parser import ParsedDoc, normalize_text, parse_master_document
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)

EDIT_ROLES = frozenset({"owner", "organizer", "fileOrganizer", "writer"})
_DOC_ID_IN_URL = re.compile(r"/d/([A-Za-z0-9_\-]{10,128})")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$")
MAX_ERRORS_SHOWN = 20
ENTITY = "master_doc"


@dataclass(frozen=True)
class SyncOutcome:
    resultado: str  # sin_cambios | aplicada | pendiente_aprobacion | invalida | rechazada_antes
    version: str | None
    errores: list[str]
    cambios_sensibles: list[str]


def extract_doc_id(value: str) -> str:
    """Acepta el ID del documento o la URL de Google Docs."""
    text = value.strip()
    match = _DOC_ID_IN_URL.search(text)
    candidate = match.group(1) if match else text
    return check_id(candidate)


class MasterDocService:
    def __init__(self, runtime: GoogleRuntime) -> None:
        self._rt = runtime

    # ================================================================================ estado
    def _state(self, session: Session) -> dict[str, Any]:
        return GoogleStateRepository(session).get(KEY_MASTER_DOC)

    def source(self) -> dict[str, Any]:
        with self._rt.session_factory() as session:
            state = self._state(session)
        return {"id": state.get("doc_id"), "nombre": state.get("doc_name")}

    # ======================================================================== configuración
    async def select_source(
        self, doc_ref: str, *, actor: str, session_ref: str | None
    ) -> dict[str, Any]:
        self._rt.auth.require_scope(SCOPE_DRIVE_READONLY)
        doc_id = extract_doc_id(doc_ref)
        async with self._rt.open_http() as http:
            item = await GoogleApi(http, self._rt.auth, self._rt.sleep).get_file(doc_id)
        if item.mime != DOC_MIME or item.trashed:
            raise ValidationAppError("El elemento elegido no es un documento de Google Docs.")
        name = sanitize_display_name(item.name)
        with self._rt.session_factory() as session:
            repo = GoogleStateRepository(session)
            state = repo.get(KEY_MASTER_DOC)
            if state.get("doc_id") != doc_id:
                state = {
                    "allowed_editors": state.get("allowed_editors"),
                    "doc_id": doc_id,
                    "doc_name": name,
                    "elegido_en": self._rt.clock.now().isoformat(),
                }
            repo.put(KEY_MASTER_DOC, state)
            self._rt.audit(
                session,
                actor=actor,
                action="master_doc.source_selected",
                entity_type=ENTITY,
                entity_id=doc_id,
                payload={"session": session_ref, "nombre": name},
            )
            session.commit()
        return self.source()

    def allowed_editors(self) -> list[str] | None:
        with self._rt.session_factory() as session:
            value = self._state(session).get("allowed_editors")
        return [str(v) for v in value] if isinstance(value, list) else None

    def set_allowed_editors(
        self, emails: list[str], *, actor: str, session_ref: str | None
    ) -> list[str]:
        clean = sorted({e.strip().lower() for e in emails if e.strip()})
        if len(clean) > 50 or any(not _EMAIL.match(e) for e in clean):
            raise ValidationAppError("La lista de editores contiene un correo no válido.")
        with self._rt.session_factory() as session:
            GoogleStateRepository(session).update(KEY_MASTER_DOC, allowed_editors=clean)
            self._rt.audit(
                session,
                actor=actor,
                action="master_doc.editors_updated",
                entity_type=ENTITY,
                entity_id=None,
                payload={"session": session_ref, "editores": len(clean)},
            )
            session.commit()
        return clean

    # ================================================================================ sync
    async def sync(self, *, actor: str = "sistema") -> SyncOutcome:
        self._rt.auth.require_scope(SCOPE_DRIVE_READONLY)
        with self._rt.session_factory() as session:
            state = self._state(session)
        doc_id = state.get("doc_id")
        if not isinstance(doc_id, str) or not doc_id:
            raise ValidationAppError("Primero elija el documento maestro.")
        oversize = False
        raw = b""
        try:
            async with self._rt.open_http() as http:
                api = GoogleApi(http, self._rt.auth, self._rt.sleep)
                meta = await api.get_file_raw(
                    doc_id,
                    "id,name,mimeType,modifiedTime,trashed,"
                    "lastModifyingUser(displayName,emailAddress)",
                )
                if meta.get("trashed") or meta.get("mimeType") != DOC_MIME:
                    raise ValidationAppError("El documento maestro ya no existe o no es un Doc.")
                try:
                    raw = await api.export_text(doc_id, max_bytes=EXPORT_HARD_CAP_BYTES + 4096)
                except (BlockedRequestError, ExportTooLargeError):
                    oversize = True
                permissions = await self._read_permissions(api, doc_id)
        except (GoogleReauthRequiredError, GoogleNotConnectedError):
            raise
        except AppError as exc:
            # Falla de sincronización: se conserva la última versión válida (solo se registra).
            self._record_attempt(ok=False, errors=[exc.message])
            raise
        return self._ingest(doc_id, meta, raw, oversize, permissions, actor)

    def run_job(self) -> SyncOutcome | None:
        """Función SÍNCRONA para el scheduler. Nunca lanza."""
        try:
            return asyncio.run(self.sync(actor="sistema"))
        except AppError:
            return None
        except Exception:
            logger.exception("Documento maestro: falló la sincronización periódica")
            return None

    def _record_attempt(self, *, ok: bool, errors: list[str]) -> None:
        with self._rt.session_factory() as session:
            now = self._rt.clock.now().isoformat()
            repo = GoogleStateRepository(session)
            changes: dict[str, Any] = {
                "ultimo_intento": {"en": now, "ok": ok, "errores": errors[:MAX_ERRORS_SHOWN]}
            }
            if ok:
                changes["validado_en"] = now
            repo.update(KEY_MASTER_DOC, **changes)
            session.commit()

    # --------------------------------------------------------------------- lectura -> versión
    def _ingest(
        self,
        doc_id: str,
        meta: dict[str, Any],
        raw: bytes,
        oversize: bool,
        permissions: dict[str, Any],
        actor: str,
    ) -> SyncOutcome:
        now = self._rt.clock.now()
        modifier = meta.get("lastModifyingUser") or {}
        modified_by = {
            "nombre": sanitize_display_name(str(modifier.get("displayName", "")))[:100],
            "correo": str(modifier.get("emailAddress", ""))[:120],
        }
        errors: list[str] = []
        parsed: ParsedDoc | None = None
        text = ""
        if oversize or len(raw) > MASTER_DOC_MAX_BYTES:
            errors.append(
                "El documento supera los 200 kB de texto exportado; se conserva la última "
                "versión válida."
            )
            content_hash = hashlib.sha256(
                b"oversize:" + str(meta.get("modifiedTime", "")).encode("utf-8")
            ).hexdigest()
        else:
            text = normalize_text(raw.decode("utf-8", errors="replace"))
            content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            parsed = parse_master_document(text, today=to_local(now).date())
            errors = list(parsed.errors)
        is_valid = not errors

        with self._rt.session_factory() as session:
            repo = MasterDocRepository(session)
            gstate = GoogleStateRepository(session)
            state = gstate.get(KEY_MASTER_DOC)
            version = repo.get_by_hash(doc_id, content_hash)
            is_new = version is None
            if version is None:
                version = repo.add(
                    MasterDocVersion(
                        doc_id=doc_id,
                        content_hash=content_hash,
                        content=text,
                        is_valid=is_valid,
                        validation_errors=errors[:MAX_ERRORS_SHOWN] or None,
                        parsed=parsed.to_json() if parsed is not None else None,
                        fetched_at=now,
                    )
                )
            state["ultima_lectura"] = now.isoformat()
            state["ultimo_modificador"] = modified_by
            state["latest_version_id"] = version.id
            outcome = self._decide(session, state, version, parsed, is_valid, errors, is_new)
            self._apply_permissions(session, state, permissions)
            gstate.put(KEY_MASTER_DOC, state)
            if is_new:
                self._rt.audit(
                    session,
                    actor=actor,
                    action="master_doc.synced",
                    entity_type=ENTITY,
                    entity_id=str(version.id),
                    payload={
                        "hash": content_hash[:16],
                        "valida": is_valid,
                        "resultado": outcome.resultado,
                        "modificado_por": modified_by,
                        "cambios_sensibles": outcome.cambios_sensibles,
                    },
                )
            session.commit()
        return outcome

    def _decide(
        self,
        session: Session,
        state: dict[str, Any],
        version: MasterDocVersion,
        parsed: ParsedDoc | None,
        is_valid: bool,
        errors: list[str],
        is_new: bool,
    ) -> SyncOutcome:
        now_iso = self._rt.clock.now().isoformat()
        repo = MasterDocRepository(session)
        approved_id = state.get("approved_version_id")
        previous_pending = state.get("pending_version_id")
        if not is_valid or parsed is None:
            state["ultimo_intento"] = {
                "en": now_iso,
                "ok": False,
                "errores": errors[:MAX_ERRORS_SHOWN],
            }
            if is_new:
                create_notification(
                    session,
                    self._rt.clock,
                    level=NotificationLevel.ADVERTENCIA,
                    title="El documento maestro tiene errores",
                    message=(
                        "Se sigue usando la última versión válida. Corrija el documento: "
                        + "; ".join(errors[:3])
                    ),
                    entity_type=ENTITY,
                    entity_id=str(version.id),
                )
            return SyncOutcome(
                "invalida", self._version_label(approved_id), errors[:MAX_ERRORS_SHOWN], []
            )

        state["ultimo_intento"] = {"en": now_iso, "ok": True, "errores": []}
        state["validado_en"] = now_iso
        baseline: ParsedDoc | None = None
        if approved_id is not None:
            approved = repo.get(int(approved_id))
            baseline = ParsedDoc.from_json(approved.parsed) if approved else None
        if approved_id == version.id:
            state["pending_version_id"] = None
            return SyncOutcome("sin_cambios", str(version.id), [], [])
        diffs = sensitive_diff(baseline, parsed)
        sections = [d.title for d in diffs]
        if not diffs:
            state["approved_version_id"] = version.id
            state["pending_version_id"] = None
            return SyncOutcome("aplicada", str(version.id), [], [])
        if version.content_hash in state.get("rejected_hashes", []):
            state["pending_version_id"] = None
            return SyncOutcome("rechazada_antes", self._version_label(approved_id), [], sections)
        state["pending_version_id"] = version.id
        if previous_pending != version.id:
            create_notification(
                session,
                self._rt.clock,
                level=NotificationLevel.ADVERTENCIA,
                title="Cambios del documento maestro pendientes de aprobación",
                message=(
                    "El documento maestro cambió en: "
                    + ", ".join(sections)
                    + ". Revise las diferencias y apruebe o rechace. Mientras tanto se usa "
                    "la última versión aprobada."
                ),
                entity_type=ENTITY,
                entity_id=str(version.id),
            )
        return SyncOutcome("pendiente_aprobacion", self._version_label(approved_id), [], sections)

    @staticmethod
    def _version_label(version_id: Any) -> str | None:
        return str(version_id) if version_id is not None else None

    # ================================================================================ permisos
    async def _read_permissions(self, api: GoogleApi, doc_id: str) -> dict[str, Any]:
        try:
            perms = await api.list_permissions(doc_id)
        except GooglePermissionError:
            # Limitación: con drive.readonly Google solo muestra los permisos a quien puede
            # compartir el documento. Se registra y no se bloquea la sincronización.
            return {"estado": "no_disponible", "editores": [], "publico": False}
        editors = sorted(
            {
                (p.email or p.name or p.id).lower(): p.role
                for p in perms
                if p.type in ("user", "group") and p.role in EDIT_ROLES
            }.items()
        )
        public = any(p.type == "anyone" for p in perms)
        domain_edit = any(p.type == "domain" and p.role in EDIT_ROLES for p in perms)
        return {
            "estado": "ok",
            "editores": [{"correo": e, "rol": r} for e, r in editors],
            "publico": public,
            "dominio_edita": domain_edit,
        }

    def _apply_permissions(
        self, session: Session, state: dict[str, Any], current: dict[str, Any]
    ) -> None:
        previous = state.get("permisos") or {}
        alerts: list[str] = []
        if current.get("estado") == "ok":
            if current.get("publico"):
                alerts.append("El documento está compartido con cualquiera que tenga el enlace.")
            if current.get("dominio_edita"):
                alerts.append("Todo un dominio puede editar el documento.")
            allowed = state.get("allowed_editors")
            if isinstance(allowed, list):
                extra = [e["correo"] for e in current["editores"] if e["correo"] not in allowed]
                if extra:
                    alerts.append("Editores fuera de la lista autorizada: " + ", ".join(extra))
            if previous.get("estado") == "ok":
                before = {e["correo"]: e["rol"] for e in previous.get("editores", [])}
                after = {e["correo"]: e["rol"] for e in current["editores"]}
                if before != after:
                    added = sorted(set(after) - set(before))
                    removed = sorted(set(before) - set(after))
                    detail = []
                    if added:
                        detail.append("nuevos: " + ", ".join(added))
                    if removed:
                        detail.append("quitados: " + ", ".join(removed))
                    if not detail:
                        detail.append("cambió el rol de algún editor")
                    alerts.append(
                        "Cambiaron los permisos del documento (" + "; ".join(detail) + ")."
                    )
                    self._rt.audit(
                        session,
                        actor="sistema",
                        action="master_doc.permissions_changed",
                        entity_type=ENTITY,
                        entity_id=None,
                        payload={"nuevos": added, "quitados": removed},
                    )
        new_alerts = [a for a in alerts if a not in previous.get("alertas", [])]
        if new_alerts:
            create_notification(
                session,
                self._rt.clock,
                level=NotificationLevel.ERROR,
                title="Cambió el acceso al documento maestro",
                message=" ".join(new_alerts),
                entity_type=ENTITY,
                entity_id="permisos",
            )
        state["permisos"] = {
            **current,
            "alertas": alerts,
            "revisado_en": self._rt.clock.now().isoformat(),
        }

    # ================================================================================ aprobación
    def approve(self, version: str, *, actor: str, session_ref: str | None) -> dict[str, Any]:
        return self._decide_pending(version, approve=True, actor=actor, session_ref=session_ref)

    def reject(self, version: str, *, actor: str, session_ref: str | None) -> dict[str, Any]:
        return self._decide_pending(version, approve=False, actor=actor, session_ref=session_ref)

    def _decide_pending(
        self, version: str, *, approve: bool, actor: str, session_ref: str | None
    ) -> dict[str, Any]:
        with self._rt.session_factory() as session:
            gstate = GoogleStateRepository(session)
            state = gstate.get(KEY_MASTER_DOC)
            pending = state.get("pending_version_id")
            if pending is None or str(pending) != str(version):
                raise ConflictError("No hay cambios pendientes de aprobación con esa versión.")
            row = MasterDocRepository(session).get(int(pending))
            if row is None or not row.is_valid:
                raise ConflictError("La versión pendiente ya no es válida.")
            sections = [
                d.title
                for d in sensitive_diff(
                    self._approved_parsed(session, state), ParsedDoc.from_json(row.parsed)
                )
            ]
            if approve:
                state["approved_version_id"] = row.id
            else:
                rejected = list(state.get("rejected_hashes", []))
                rejected.append(row.content_hash)
                state["rejected_hashes"] = rejected[-20:]
            state["pending_version_id"] = None
            gstate.put(KEY_MASTER_DOC, state)
            self._rt.audit(
                session,
                actor=actor,
                action="master_doc.approved" if approve else "master_doc.rejected",
                entity_type=ENTITY,
                entity_id=str(row.id),
                payload={
                    "session": session_ref,
                    "secciones": sections,
                    "hash": row.content_hash[:16],
                },
            )
            session.commit()
        return {"version": str(version), "aprobada": approve}

    @staticmethod
    def _approved_parsed(session: Session, state: dict[str, Any]) -> ParsedDoc | None:
        approved_id = state.get("approved_version_id")
        if approved_id is None:
            return None
        row = MasterDocRepository(session).get(int(approved_id))
        return ParsedDoc.from_json(row.parsed) if row is not None else None

    # ================================================================================ lecturas
    def contract_view(self) -> dict[str, Any]:
        """Forma EXACTA del contrato: ``{version, estado, validado_en?, errores?}``."""
        with self._rt.session_factory() as session:
            state = self._state(session)
        approved = state.get("approved_version_id")
        attempt = state.get("ultimo_intento")
        has_any = state.get("latest_version_id") is not None or attempt is not None
        out: dict[str, Any] = {
            "version": str(approved) if approved is not None else None,
            "estado": "sin_cargar",
        }
        if not has_any:
            return out
        if isinstance(attempt, dict) and not attempt.get("ok", True):
            out["estado"] = "con_errores"
            out["errores"] = list(attempt.get("errores", []))[:MAX_ERRORS_SHOWN]
        else:
            out["estado"] = "valido"
        if state.get("validado_en"):
            out["validado_en"] = state["validado_en"]
        return out

    def changes_view(self) -> dict[str, Any]:
        with self._rt.session_factory() as session:
            state = self._state(session)
            pending_id = state.get("pending_version_id")
            pending: dict[str, Any] | None = None
            if pending_id is not None:
                row = MasterDocRepository(session).get(int(pending_id))
                if row is not None:
                    diffs: list[SectionDiff] = sensitive_diff(
                        self._approved_parsed(session, state), ParsedDoc.from_json(row.parsed)
                    )
                    pending = {
                        "version": str(row.id),
                        "leida_en": row.fetched_at.isoformat() if row.fetched_at else None,
                        "modificado_por": state.get("ultimo_modificador"),
                        "cambios": [d.to_json() for d in diffs],
                    }
        permisos = state.get("permisos") or {}
        return {
            "pendiente": pending,
            "permisos": {
                "estado": permisos.get("estado", "sin_revisar"),
                "editores": permisos.get("editores", []),
                "publico": bool(permisos.get("publico", False)),
                "alertas": permisos.get("alertas", []),
                "revisado_en": permisos.get("revisado_en"),
            },
            "editores_autorizados": state.get("allowed_editors"),
            "ultimo_modificador": state.get("ultimo_modificador"),
        }
