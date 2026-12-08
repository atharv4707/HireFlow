from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.application import Application, ApplicationSource, ApplicationStatus
from app.models.candidate import Candidate
from app.models.job import Job, JobStatus
from app.models.pipeline import ApplicationStageHistory
from app.models.user import User, UserRole
from app.schemas.application import (
    ApplicationRead,
    PublicApplicationCreate,
    RecruiterApplicationCreate,
)
from app.schemas.common import PaginatedResponse
from app.services.notifications import (
    add_candidate_notification,
    notify_organization_managers,
)

ApplicationSort = Literal[
    "applied_at", "created_at", "updated_at", "candidate_name", "job_title", "status"
]


def _organization_id(user: User) -> str:
    if user.organization_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An organization must be assigned before accessing applications",
        )
    return user.organization_id


def _require_manager(user: User) -> str:
    if user.role not in (UserRole.ADMIN, UserRole.RECRUITER):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    return _organization_id(user)


def _query_for_user(user: User) -> Select:
    statement = select(Application).join(Application.candidate).join(Application.job)
    if user.role in (UserRole.ADMIN, UserRole.RECRUITER):
        statement = statement.where(Application.organization_id == _organization_id(user))
    elif user.role == UserRole.CANDIDATE:
        statement = statement.where(
            Candidate.user_id == user.id,
            Candidate.deleted_at.is_(None),
        )
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    return statement


def _read(application: Application) -> ApplicationRead:
    return ApplicationRead(
        id=application.id,
        job_id=application.job_id,
        job_title=application.job.title,
        candidate_id=application.candidate_id,
        candidate_name=application.candidate.full_name,
        candidate_email=application.candidate.email,
        status=application.status,
        applied_at=application.applied_at,
        cover_letter=application.cover_letter,
        source=application.source,
        withdrawn_at=application.withdrawn_at,
        created_at=application.created_at,
        updated_at=application.updated_at,
    )


def _load_application(db: Session, user: User, application_id: str) -> Application:
    application = db.scalar(
        _query_for_user(user)
        .where(Application.id == application_id, Candidate.deleted_at.is_(None))
        .options(joinedload(Application.job), joinedload(Application.candidate))
    )
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found")
    return application


def _get_open_job(db: Session, job_id: str) -> Job:
    job = db.scalar(select(Job).where(Job.id == job_id, Job.status == JobStatus.OPEN))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Open job not found")
    return job


def _get_tenant_job(db: Session, organization_id: str, job_id: str) -> Job:
    job = db.scalar(select(Job).where(Job.id == job_id, Job.organization_id == organization_id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if job.status != JobStatus.OPEN:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Applications can only be created for open jobs",
        )
    return job


def _ensure_not_duplicate(db: Session, organization_id: str, job_id: str, candidate_id: str) -> None:
    existing = db.scalar(
        select(Application.id).where(
            Application.organization_id == organization_id,
            Application.job_id == job_id,
            Application.candidate_id == candidate_id,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This candidate has already applied to this job",
        )


def submit_public_application(
    db: Session,
    user: User,
    job_id: str,
    payload: PublicApplicationCreate,
) -> ApplicationRead:
    if user.role != UserRole.CANDIDATE:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Candidate role is required")
    job = _get_open_job(db, job_id)
    candidate = db.scalar(
        select(Candidate).where(
            Candidate.organization_id == job.organization_id,
            Candidate.user_id == user.id,
            Candidate.deleted_at.is_(None),
        )
    )
    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A candidate profile must be provisioned before applying",
        )
    _ensure_not_duplicate(db, job.organization_id, job.id, candidate.id)
    application = Application(
        organization_id=job.organization_id,
        job_id=job.id,
        candidate_id=candidate.id,
        created_by_user_id=user.id,
        status=ApplicationStatus.APPLIED,
        cover_letter=payload.cover_letter,
        source=ApplicationSource.CAREERS,
    )
    db.add(application)
    db.flush()
    db.add(
        ApplicationStageHistory(
            organization_id=application.organization_id,
            application_id=application.id,
            previous_stage=None,
            new_stage=ApplicationStatus.APPLIED,
            changed_by_user_id=user.id,
            changed_at=application.applied_at,
        )
    )
    add_candidate_notification(
        db,
        candidate,
        notification_type="application_submitted",
        title="Application submitted",
        message=f"Your application for {job.title} was submitted.",
        application_id=application.id,
    )
    notify_organization_managers(
        db,
        organization_id=application.organization_id,
        notification_type="application_created",
        title="New job application",
        message=f"{candidate.full_name} applied for {job.title}.",
        application_id=application.id,
    )
    db.commit()
    return _read(_load_application(db, user, application.id))


def create_application_for_candidate(
    db: Session,
    user: User,
    payload: RecruiterApplicationCreate,
) -> ApplicationRead:
    organization_id = _require_manager(user)
    job = _get_tenant_job(db, organization_id, payload.job_id)
    candidate = db.scalar(
        select(Candidate).where(
            Candidate.id == payload.candidate_id,
            Candidate.organization_id == organization_id,
            Candidate.deleted_at.is_(None),
        )
    )
    if candidate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found")
    _ensure_not_duplicate(db, organization_id, job.id, candidate.id)
    application = Application(
        organization_id=organization_id,
        job_id=job.id,
        candidate_id=candidate.id,
        created_by_user_id=user.id,
        status=ApplicationStatus.APPLIED,
        cover_letter=payload.cover_letter,
        source=ApplicationSource(payload.source),
    )
    db.add(application)
    db.flush()
    db.add(
        ApplicationStageHistory(
            organization_id=application.organization_id,
            application_id=application.id,
            previous_stage=None,
            new_stage=ApplicationStatus.APPLIED,
            changed_by_user_id=user.id,
            changed_at=application.applied_at,
        )
    )
    add_candidate_notification(
        db,
        candidate,
        notification_type="application_created",
        title="Application recorded",
        message=f"A recruiter recorded an application for {job.title}.",
        application_id=application.id,
    )
    db.commit()
    return _read(_load_application(db, user, application.id))


def _filtered_query(
    statement: Select,
    *,
    search: str | None,
    job_id: str | None,
    candidate_id: str | None,
    application_status: ApplicationStatus | None,
    source: ApplicationSource | None,
) -> Select:
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                Candidate.full_name.ilike(term),
                Candidate.email.ilike(term),
                Job.title.ilike(term),
            )
        )
    if job_id:
        statement = statement.where(Application.job_id == job_id)
    if candidate_id:
        statement = statement.where(Application.candidate_id == candidate_id)
    if application_status is not None:
        statement = statement.where(Application.status == application_status)
    if source is not None:
        statement = statement.where(Application.source == source)
    return statement


def list_applications(
    db: Session,
    user: User,
    *,
    page: int,
    page_size: int,
    search: str | None,
    job_id: str | None,
    candidate_id: str | None,
    application_status: ApplicationStatus | None,
    source: ApplicationSource | None,
    sort_by: ApplicationSort,
    sort_order: Literal["asc", "desc"],
) -> PaginatedResponse[ApplicationRead]:
    statement = _filtered_query(
        _query_for_user(user).where(Candidate.deleted_at.is_(None)),
        search=search,
        job_id=job_id,
        candidate_id=candidate_id,
        application_status=application_status,
        source=source,
    )
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    order_column = {
        "applied_at": Application.applied_at,
        "created_at": Application.created_at,
        "updated_at": Application.updated_at,
        "candidate_name": Candidate.full_name,
        "job_title": Job.title,
        "status": Application.status,
    }[sort_by]
    direction = order_column.asc() if sort_order == "asc" else order_column.desc()
    applications = db.scalars(
        statement.options(joinedload(Application.job), joinedload(Application.candidate))
        .order_by(direction, Application.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse.build(
        [_read(application) for application in applications],
        total,
        page,
        page_size,
    )


def get_application(db: Session, user: User, application_id: str) -> ApplicationRead:
    return _read(_load_application(db, user, application_id))


def list_job_applications(
    db: Session,
    user: User,
    job_id: str,
    *,
    page: int,
    page_size: int,
    search: str | None,
    application_status: ApplicationStatus | None,
    sort_by: ApplicationSort,
    sort_order: Literal["asc", "desc"],
) -> PaginatedResponse[ApplicationRead]:
    organization_id = _require_manager(user)
    job = db.scalar(select(Job.id).where(Job.id == job_id, Job.organization_id == organization_id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return list_applications(
        db,
        user,
        page=page,
        page_size=page_size,
        search=search,
        job_id=job_id,
        candidate_id=None,
        application_status=application_status,
        source=None,
        sort_by=sort_by,
        sort_order=sort_order,
    )


def list_candidate_applications(
    db: Session,
    user: User,
    candidate_id: str,
    *,
    page: int,
    page_size: int,
    application_status: ApplicationStatus | None,
    sort_by: ApplicationSort,
    sort_order: Literal["asc", "desc"],
) -> PaginatedResponse[ApplicationRead]:
    if user.role == UserRole.CANDIDATE:
        candidate = db.scalar(
            select(Candidate.id).where(
                Candidate.id == candidate_id,
                Candidate.user_id == user.id,
                Candidate.deleted_at.is_(None),
            )
        )
        if candidate is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found")
    elif user.role not in (UserRole.ADMIN, UserRole.RECRUITER):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    else:
        organization_id = _require_manager(user)
        candidate = db.scalar(
            select(Candidate.id).where(
                Candidate.id == candidate_id,
                Candidate.organization_id == organization_id,
                Candidate.deleted_at.is_(None),
            )
        )
        if candidate is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found")
    return list_applications(
        db,
        user,
        page=page,
        page_size=page_size,
        search=None,
        job_id=None,
        candidate_id=candidate_id,
        application_status=application_status,
        source=None,
        sort_by=sort_by,
        sort_order=sort_order,
    )


def withdraw_application(db: Session, user: User, application_id: str) -> ApplicationRead:
    if user.role != UserRole.CANDIDATE:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only candidates may withdraw applications")
    application = _load_application(db, user, application_id)
    if application.status != ApplicationStatus.APPLIED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only active applications can be withdrawn",
        )
    application.status = ApplicationStatus.WITHDRAWN
    application.withdrawn_at = datetime.now(timezone.utc)
    application.updated_at = application.withdrawn_at
    db.add(
        ApplicationStageHistory(
            organization_id=application.organization_id,
            application_id=application.id,
            previous_stage=ApplicationStatus.APPLIED,
            new_stage=ApplicationStatus.WITHDRAWN,
            changed_by_user_id=user.id,
            changed_at=application.withdrawn_at,
        )
    )
    notify_organization_managers(
        db,
        organization_id=application.organization_id,
        notification_type="application_withdrawn",
        title="Application withdrawn",
        message=f"{application.candidate.full_name} withdrew from {application.job.title}.",
        application_id=application.id,
    )
    db.commit()
    return _read(_load_application(db, user, application.id))
