"""Google Calendar opcional, de solo escritura e idempotente (ADR-013, F3-11)."""

from __future__ import annotations

import asyncio
import re
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.integrations.google.constants import KEY_CALENDAR
from app.integrations.google.errors import GoogleScopeMissingError
from app.integrations.google.runtime import GoogleRuntime
from app.models.campaigns import Campaign
from app.models.enums import CampaignStatus, Platform, PublishStatus
from app.models.publishing import Post, PostTarget
from app.repositories.google_state_repository import GoogleStateRepository
from app.services.calendar_sync import CalendarSyncService, event_id_for
from tests.google.fake_google import FakeGoogle
from tests.google.helpers import NOW, audit_actions, connect


@pytest.fixture
def cal(runtime: GoogleRuntime) -> CalendarSyncService:
    connect(runtime, calendar=True)
    return CalendarSyncService(runtime)


def add_target(
    rt: GoogleRuntime,
    caption: str = "Bordados\npersonalizados",
    *,
    days: int = 1,
    simulated: bool = True,
    status: PublishStatus = PublishStatus.PROGRAMADO,
) -> int:
    with rt.session_factory() as s:
        post = Post(caption=caption)
        target = PostTarget(
            post=post,
            platform=Platform.INSTAGRAM,
            status=status,
            scheduled_for=NOW + timedelta(days=days),
            is_simulated=simulated,
        )
        s.add_all([post, target])
        s.commit()
        return target.id


def add_campaign(rt: GoogleRuntime, name: str = "Navidad Perchas") -> int:
    with rt.session_factory() as s:
        camp = Campaign(
            name=name,
            status=CampaignStatus.ACTIVA,
            starts_on=date(2026, 12, 1),
            ends_on=date(2026, 12, 24),
        )
        s.add(camp)
        s.commit()
        return camp.id


def run(service: CalendarSyncService) -> object:
    return asyncio.run(service.sync())


def only_calendar(fake: FakeGoogle) -> tuple[str, dict[str, dict[str, object]]]:
    assert len(fake.calendars) == 1
    cid = next(iter(fake.calendars))
    return cid, fake.events[cid]  # type: ignore[return-value]


def test_F3_11_calendar_es_opcional_sin_scope_no_hace_nada(
    runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    connect(runtime, calendar=False)
    service = CalendarSyncService(runtime)
    assert service.is_enabled() is False
    with pytest.raises(GoogleScopeMissingError):
        run(service)
    assert service.run_job() is None
    assert not fake.calls("/calendar/v3")  # ni una llamada a Calendar
    with pytest.raises(GoogleScopeMissingError):
        service.set_enabled(True, actor="panel", session_ref=None)


def test_F3_11_crea_el_calendario_dedicado_y_los_eventos(
    cal: CalendarSyncService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    target_id = add_target(runtime)
    camp_id = add_campaign(runtime)
    result = run(cal)
    assert (result.creados, result.actualizados, result.eliminados) == (2, 0, 0)  # type: ignore[attr-defined]
    cid, events = only_calendar(fake)
    assert fake.calendars[cid] == {
        "summary": "Perchas – Publicaciones",
        "timeZone": "America/Bogota",
    }
    post_event = events[event_id_for(f"post_target:{target_id}")]
    assert post_event["summary"] == "[SIMULADOR] Instagram: Bordados personalizados"
    assert post_event["start"]["timeZone"] == "America/Bogota"  # type: ignore[index]
    assert post_event["start"]["dateTime"].endswith("-05:00")  # type: ignore[index]
    camp_event = events[event_id_for(f"campaign:{camp_id}")]
    assert camp_event["start"] == {"date": "2026-12-01"}
    assert camp_event["end"] == {"date": "2026-12-25"}  # el fin de un evento de día es exclusivo
    assert all(re.fullmatch(r"[a-v0-9]{5,100}", eid) for eid in events)  # IDs válidos para Google
    with runtime.session_factory() as s:
        assert "calendar.sync" in audit_actions(s)


def test_F3_11_es_idempotente_y_de_solo_escritura(
    cal: CalendarSyncService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    add_target(runtime)
    add_campaign(runtime)
    run(cal)
    posts_before = len(fake.calls("/events", "POST"))
    second = run(cal)
    assert (second.creados, second.actualizados, second.sin_cambios) == (0, 0, 2)  # type: ignore[attr-defined]
    assert len(fake.calls("/events", "POST")) == posts_before  # nada que reenviar
    assert len(fake.calendars) == 1  # no se creó otro calendario
    assert not [r for r in fake.calls("/events", "GET")]  # nunca lee eventos (solo escritura)
    assert not fake.calls("/calendarList") and not fake.calls("/users/me")


def test_F3_11_un_evento_ya_existente_se_actualiza_sin_duplicar(
    cal: CalendarSyncService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    tid = add_target(runtime)
    run(cal)
    with runtime.session_factory() as s:
        post = s.scalars(select(Post)).one()
        post.caption = "Texto nuevo"
        s.commit()
    result = run(cal)
    assert (result.creados, result.actualizados) == (0, 1)  # type: ignore[attr-defined]
    _, events = only_calendar(fake)
    assert len(events) == 1
    assert events[event_id_for(f"post_target:{tid}")]["summary"].endswith("Texto nuevo")  # type: ignore[attr-defined]
    # Estado local perdido (p. ej. restauración de respaldo): el 409 de Google evita duplicar.
    with runtime.session_factory() as s:
        GoogleStateRepository(s).update(KEY_CALENDAR, eventos={})
        s.commit()
    again = run(cal)
    assert (again.creados, again.actualizados) == (0, 1)  # type: ignore[attr-defined]
    assert len(only_calendar(fake)[1]) == 1


def test_F3_11_lo_que_ya_no_aplica_se_elimina_del_calendario(
    cal: CalendarSyncService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    tid = add_target(runtime)
    run(cal)
    with runtime.session_factory() as s:
        s.get(PostTarget, tid).status = PublishStatus.OMITIDO  # type: ignore[union-attr]
        s.commit()
    result = run(cal)
    assert result.eliminados == 1  # type: ignore[attr-defined]
    assert only_calendar(fake)[1] == {}


def test_F3_11_si_el_dueno_borra_el_calendario_se_recrea(
    cal: CalendarSyncService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    add_target(runtime)
    run(cal)
    fake.calendars.clear()
    fake.events.clear()
    result = run(cal)
    assert result.creados == 1  # type: ignore[attr-defined]
    assert len(fake.calendars) == 1


def test_F3_11_desactivar_detiene_la_sincronizacion(
    cal: CalendarSyncService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    add_target(runtime)
    assert cal.is_enabled() is True
    cal.set_enabled(False, actor="panel", session_ref="abc")
    assert cal.is_enabled() is False and cal.run_job() is None
    assert not fake.calls("/calendar/v3")
    with runtime.session_factory() as s:
        assert "calendar.disabled" in audit_actions(s)
    cal.set_enabled(True, actor="panel", session_ref="abc")
    assert cal.run_job() is not None


def test_F3_11_eventos_fuera_de_ventana_o_de_campanas_finalizadas_no_se_envian(
    cal: CalendarSyncService, runtime: GoogleRuntime, fake: FakeGoogle
) -> None:
    add_target(runtime, days=200)  # fuera de los 90 días
    add_target(runtime, "otra", days=-30)  # muy atrás
    with runtime.session_factory() as s:
        s.add(
            Campaign(
                name="Vieja",
                status=CampaignStatus.FINALIZADA,
                starts_on=date(2026, 12, 1),
                ends_on=date(2026, 12, 2),
            )
        )
        s.commit()
    result = run(cal)
    assert result.creados == 0  # type: ignore[attr-defined]
    assert only_calendar(fake)[1] == {}


def test_F3_11_el_trabajo_para_el_scheduler_no_lanza_ante_errores(
    cal: CalendarSyncService, runtime: GoogleRuntime
) -> None:
    add_target(runtime)
    runtime.auth.clear_cache()
    from app.integrations.google.constants import SECRET_REFRESH_TOKEN

    runtime.secrets.delete(SECRET_REFRESH_TOKEN)  # desconectado entre medias
    assert cal.run_job() is None
