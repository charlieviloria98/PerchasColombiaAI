from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Job, MediaFile, Post, PostTarget
from app.models.enums import JobType, MediaType, Platform, PublishStatus


def test_unicidad_drive_file_id(session: Session) -> None:
    for _ in range(2):
        session.add(MediaFile(drive_file_id="abc", name="a.jpg", media_type=MediaType.IMAGEN))
    with pytest.raises(IntegrityError):
        session.commit()


def test_unicidad_idempotency_key(session: Session) -> None:
    session.add(Job(job_type=JobType.PUBLICAR, idempotency_key="k1"))
    session.commit()
    session.add(Job(job_type=JobType.PUBLICAR, idempotency_key="k1"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_unicidad_post_target(session: Session) -> None:
    post = Post(caption="hola")
    post.targets = [PostTarget(platform=Platform.FACEBOOK)]
    session.add(post)
    session.commit()
    session.add(PostTarget(post_id=post.id, platform=Platform.FACEBOOK))
    with pytest.raises(IntegrityError):
        session.commit()


def test_fechas_utc_y_estado_por_defecto(session: Session) -> None:
    job = Job(job_type=JobType.PUBLICAR, idempotency_key="k2")
    session.add(job)
    session.commit()
    session.refresh(job)
    assert job.status is PublishStatus.PENDIENTE
    assert job.created_at.tzinfo is UTC
    assert len(job.id) == 36
    before = job.updated_at
    job.attempts = 1
    session.commit()
    assert job.updated_at >= before


def test_datetime_naive_rechazado(session: Session) -> None:
    session.add(
        Job(
            job_type=JobType.PUBLICAR,
            idempotency_key="k3",
            run_at=datetime(2027, 1, 1),
        )
    )
    with pytest.raises(Exception, match="zona horaria"):
        session.commit()


def test_estado_invalido_rechazado(session: Session) -> None:
    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO jobs (id, job_type, status, idempotency_key, run_at, attempts, "
                "max_attempts, created_at, updated_at) VALUES ('x','PUBLICAR','INVENTADO','k',"
                "'2027-01-01',0,3,'2027-01-01','2027-01-01')"
            )
        )
