"""CRUD de campañas y promociones (Prompt maestro, sección 15).

* Pydantic valida los rangos (fin >= inicio, porcentaje 0..100, precios >= 0) y cada cambio queda
  en la auditoría con su diff (F6-03).
* Al crear o activar una campaña se pide ``Campañas/AAAA/MM`` al ``CampaignFolderPort``.
* Una promoción vencida nunca se publica: la vigencia se evalúa con el reloj inyectado y el
  ``Revalidator`` del motor la vuelve a comprobar al publicar.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.audit import AuditService
from app.core.clock import Clock, to_local
from app.core.config import TIMEZONE
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.campaigns import Campaign, CampaignProduct, Promotion
from app.models.enums import CampaignStatus
from app.repositories.campaign_repository import CampaignRepository
from app.schemas.campaigns import (
    CampaignCreate,
    CampaignDetail,
    CampaignItem,
    CampaignPage,
    CampaignState,
    CampaignUpdate,
    NetworkName,
    ProductIn,
    ProductOut,
    PromotionIn,
    PromotionOut,
)
from app.services.campaign_folders import CampaignFolderPort, NullCampaignFolderPort, month_path

logger = logging.getLogger(__name__)

ALL_NETWORKS: tuple[NetworkName, ...] = ("facebook", "instagram", "tiktok", "whatsapp")
_TO_DB: dict[str, CampaignStatus] = {
    "borrador": CampaignStatus.BORRADOR,
    "activa": CampaignStatus.ACTIVA,
    "finalizada": CampaignStatus.FINALIZADA,
}


def _state(status: CampaignStatus) -> CampaignState:
    if status is CampaignStatus.ACTIVA:
        return "activa"
    if status is CampaignStatus.FINALIZADA:
        return "finalizada"
    return "borrador"  # BORRADOR y PAUSADA: no se publica


def _networks(raw: list[str] | None) -> list[NetworkName]:
    if not raw:
        return list(ALL_NETWORKS)
    wanted = {n.lower() for n in raw}
    return [n for n in ALL_NETWORKS if n in wanted]


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


class CampaignService:
    def __init__(
        self,
        session: Session,
        clock: Clock,
        *,
        folders: CampaignFolderPort | None = None,
        audit_key: bytes | None = None,
        session_ref: str | None = None,
    ) -> None:
        self._session = session
        self._clock = clock
        self._repo = CampaignRepository(session)
        self._folders: CampaignFolderPort = folders or NullCampaignFolderPort()
        self._audit = AuditService(session, clock, audit_key)
        self._session_ref = session_ref
        self._tz = ZoneInfo(TIMEZONE)

    # ------------------------------------------------------------------ lectura
    def list_page(self, *, page: int, page_size: int, estado: str | None = None) -> CampaignPage:
        status = None
        if estado is not None:
            if estado not in _TO_DB:
                raise ValidationAppError("El estado debe ser borrador, activa o finalizada.")
            status = _TO_DB[estado]
        rows, total = self._repo.page(status=status, page=page, page_size=page_size)
        return CampaignPage(
            items=[self._item(c) for c in rows], total=total, page=page, page_size=page_size
        )

    def get(self, campaign_id: int) -> CampaignDetail:
        return self._detail(self._require(campaign_id))

    # ------------------------------------------------------------------ crear / cambiar
    def create(self, body: CampaignCreate) -> CampaignDetail:
        self._check_not_ended(body.estado, body.termina)
        campaign = Campaign(
            name=body.nombre,
            description=body.descripcion,
            status=_TO_DB[body.estado],
            starts_on=body.inicia,
            ends_on=body.termina,
            priority=body.prioridad,
            platforms=list(body.redes),
            max_per_week=body.max_por_semana,
            authorized_conditions=body.condiciones_autorizadas,
        )
        self._repo.add(campaign)
        self._replace_products(campaign, body.productos)
        self._request_folder(campaign)
        self._record("campaign.create", campaign, {"despues": self._snapshot(campaign)})
        self._session.commit()
        return self._detail(campaign)

    def update(self, campaign_id: int, body: CampaignUpdate) -> CampaignDetail:
        campaign = self._require(campaign_id)
        before = self._snapshot(campaign)
        was_active = campaign.status is CampaignStatus.ACTIVA
        data = body.model_fields_set
        if "nombre" in data and body.nombre is not None:
            campaign.name = body.nombre
        if "inicia" in data and body.inicia is not None:
            campaign.starts_on = body.inicia
        if "termina" in data and body.termina is not None:
            campaign.ends_on = body.termina
        if (
            campaign.starts_on is not None
            and campaign.ends_on is not None
            and campaign.ends_on < campaign.starts_on
        ):
            raise ValidationAppError("La fecha de fin no puede ser anterior a la de inicio.")
        if "redes" in data and body.redes is not None:
            campaign.platforms = list(body.redes)
        if "descripcion" in data:
            campaign.description = body.descripcion
        if "prioridad" in data and body.prioridad is not None:
            campaign.priority = body.prioridad
        if "condiciones_autorizadas" in data:
            campaign.authorized_conditions = body.condiciones_autorizadas
        if "max_por_semana" in data:
            campaign.max_per_week = body.max_por_semana
        if "estado" in data and body.estado is not None:
            self._check_not_ended(body.estado, campaign.ends_on)
            campaign.status = _TO_DB[body.estado]
        if "productos" in data and body.productos is not None:
            self._replace_products(campaign, body.productos)
        if campaign.status is CampaignStatus.ACTIVA and not was_active:
            self._request_folder(campaign)
        self._record(
            "campaign.update",
            campaign,
            {"antes": before, "despues": self._snapshot(campaign)},
        )
        self._session.commit()
        return self._detail(campaign)

    def delete(self, campaign_id: int) -> None:
        campaign = self._require(campaign_id)
        if self._repo.has_posts(campaign_id):
            raise ConflictError(
                "La campaña ya tiene publicaciones y no se puede borrar. Márquela como "
                "finalizada para que deje de usarse."
            )
        snapshot = self._snapshot(campaign)
        self._record("campaign.delete", campaign, {"antes": snapshot})
        self._repo.delete(campaign)
        self._session.commit()

    def finalize_expired(self) -> int:
        """Marca como finalizadas las campañas activas cuya fecha de fin ya pasó."""
        today = self._clock.now().astimezone(self._tz).date()
        rows = self._repo.ended_active(today)
        for campaign in rows:
            campaign.status = CampaignStatus.FINALIZADA
            self._record(
                "campaign.finalize",
                campaign,
                {"motivo": "la fecha de fin ya pasó", "fin": _iso(campaign.ends_on)},
                actor="planificador",
            )
        self._session.commit()
        return len(rows)

    # ------------------------------------------------------------------ promociones
    def list_promotions(self, campaign_id: int) -> list[PromotionOut]:
        self._require(campaign_id)
        return [self._promo_out(p) for p in self._repo.promotions(campaign_id)]

    def add_promotion(self, campaign_id: int, body: PromotionIn) -> PromotionOut:
        campaign = self._require(campaign_id)
        promo = Promotion(
            campaign_id=campaign.id,
            title=body.titulo,
            authorized_conditions=self._conditions_text(body),
            valid_from=body.vigente_desde,
            valid_to=body.vigente_hasta,
            active=body.activa,
        )
        self._repo.add_promotion(promo)
        self._record(
            "promotion.create", campaign, {"promocion": self._promo_snapshot(promo)}, promo.id
        )
        self._session.commit()
        return self._promo_out(promo)

    def update_promotion(
        self, campaign_id: int, promotion_id: int, body: PromotionIn
    ) -> PromotionOut:
        campaign = self._require(campaign_id)
        promo = self._repo.promotion(campaign_id, promotion_id)
        if promo is None:
            raise NotFoundError("No se encontró la promoción.")
        before = self._promo_snapshot(promo)
        promo.title = body.titulo
        promo.authorized_conditions = self._conditions_text(body)
        promo.valid_from = body.vigente_desde
        promo.valid_to = body.vigente_hasta
        promo.active = body.activa
        self._record(
            "promotion.update",
            campaign,
            {"antes": before, "despues": self._promo_snapshot(promo)},
            promo.id,
        )
        self._session.commit()
        return self._promo_out(promo)

    def delete_promotion(self, campaign_id: int, promotion_id: int) -> None:
        campaign = self._require(campaign_id)
        promo = self._repo.promotion(campaign_id, promotion_id)
        if promo is None:
            raise NotFoundError("No se encontró la promoción.")
        if self._repo.promotion_in_use(promo.id):
            raise ConflictError(
                "La promoción ya se usó en publicaciones y no se puede borrar. Desactívela."
            )
        self._record("promotion.delete", campaign, {"antes": self._promo_snapshot(promo)}, promo.id)
        self._repo.delete_promotion(promo)
        self._session.commit()

    # ------------------------------------------------------------------ internos
    def _require(self, campaign_id: int) -> Campaign:
        campaign = self._repo.get(campaign_id)
        if campaign is None:
            raise NotFoundError("No se encontró la campaña.")
        return campaign

    def _check_not_ended(self, estado: str, ends_on: date | None) -> None:
        today = self._clock.now().astimezone(self._tz).date()
        if estado == "activa" and ends_on is not None and ends_on < today:
            raise ValidationAppError("No se puede activar una campaña cuya fecha de fin ya pasó.")

    def _replace_products(self, campaign: Campaign, products: list[ProductIn]) -> None:
        built: list[CampaignProduct] = []
        for item in products:
            media_id = None
            if item.archivo_drive_id is not None:
                media = self._repo.media_by_drive_id(item.archivo_drive_id)
                if media is None:
                    raise ValidationAppError(
                        f"El archivo «{item.archivo_drive_id}» no está en el inventario."
                    )
                media_id = media.id
            category_id = None
            if item.categoria is not None:
                category = self._repo.category(item.categoria)
                if category is None:
                    raise ValidationAppError(f"La categoría «{item.categoria}» no existe.")
                category_id = category.id
            built.append(
                CampaignProduct(
                    name=item.nombre,
                    description=item.descripcion,
                    media_id=media_id,
                    category_id=category_id,
                    active=item.activo,
                )
            )
        campaign.products = built
        self._session.flush()

    def _request_folder(self, campaign: Campaign) -> None:
        """Pide ``Campañas/AAAA/MM``; un fallo del puerto no impide guardar la campaña."""
        when = campaign.starts_on or self._clock.now().astimezone(self._tz).date()
        campaign.drive_folder_path = month_path(when.year, when.month)
        try:
            ref = self._folders.ensure(when.year, when.month)
        except Exception:
            logger.exception("No se pudo asegurar la carpeta de la campaña en Drive")
            self._record(
                "campaign.folder_failed",
                campaign,
                {"ruta": campaign.drive_folder_path},
                actor="planificador",
            )
            return
        if ref is not None:
            campaign.drive_folder_path = ref.path
            if ref.folder_id:
                campaign.drive_folder_id = ref.folder_id
        self._record(
            "campaign.folder_requested",
            campaign,
            {"ruta": campaign.drive_folder_path, "creada": ref is not None},
            actor="planificador",
        )

    @staticmethod
    def _conditions_text(body: PromotionIn) -> str:
        text = body.condiciones_autorizadas.strip()
        if body.porcentaje_descuento is not None:
            text += f" Descuento autorizado: {body.porcentaje_descuento:g}%."
        if body.precio_cop is not None:
            text += f" Precio autorizado: ${body.precio_cop:,} COP.".replace(",", ".")
        return text

    def _snapshot(self, campaign: Campaign) -> dict[str, Any]:
        return {
            "nombre": campaign.name,
            "estado": _state(campaign.status),
            "inicia": _iso(campaign.starts_on),
            "termina": _iso(campaign.ends_on),
            "redes": _networks(campaign.platforms),
            "prioridad": campaign.priority,
            "max_por_semana": campaign.max_per_week,
            "productos": len(campaign.products),
        }

    @staticmethod
    def _promo_snapshot(promo: Promotion) -> dict[str, Any]:
        return {
            "titulo": promo.title,
            "desde": promo.valid_from.isoformat(),
            "hasta": promo.valid_to.isoformat(),
            "activa": promo.active,
        }

    def _record(
        self,
        action: str,
        campaign: Campaign,
        payload: dict[str, Any],
        promotion_id: int | None = None,
        *,
        actor: str = "panel",
    ) -> None:
        body = {"sesion": self._session_ref, **payload}
        if promotion_id is not None:
            body["promocion_id"] = promotion_id
        self._audit.record(
            actor=actor,
            action=action,
            entity_type="campaign",
            entity_id=str(campaign.id),
            payload=body,
        )

    # ------------------------------------------------------------------ vistas
    @staticmethod
    def _item(campaign: Campaign) -> CampaignItem:
        return CampaignItem(
            id=campaign.id,
            nombre=campaign.name,
            inicia=_iso(campaign.starts_on),
            termina=_iso(campaign.ends_on),
            redes=_networks(campaign.platforms),
            estado=_state(campaign.status),
        )

    def _detail(self, campaign: Campaign) -> CampaignDetail:
        base = self._item(campaign)
        products = [
            ProductOut(
                id=p.id,
                nombre=p.name,
                descripcion=p.description,
                archivo_drive_id=self._repo.media_drive_id(p.media_id),
                categoria=self._repo.category_slug(p.category_id),
                activo=p.active,
            )
            for p in campaign.products
        ]
        return CampaignDetail(
            **base.model_dump(),
            descripcion=campaign.description,
            prioridad=campaign.priority,
            condiciones_autorizadas=campaign.authorized_conditions,
            max_por_semana=campaign.max_per_week,
            carpeta_drive=campaign.drive_folder_path,
            productos=products,
            promociones=[self._promo_out(p) for p in self._repo.promotions(campaign.id)],
            creada_en=campaign.created_at,
        )

    def _promo_out(self, promo: Promotion) -> PromotionOut:
        now: datetime = self._clock.now()
        return PromotionOut(
            id=promo.id,
            titulo=promo.title,
            condiciones_autorizadas=promo.authorized_conditions,
            vigente_desde=to_local(promo.valid_from).isoformat(),
            vigente_hasta=to_local(promo.valid_to).isoformat(),
            activa=promo.active,
            vigente_ahora=promo.active and promo.valid_from <= now <= promo.valid_to,
        )
