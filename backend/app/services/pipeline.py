from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.application import Application, ApplicationStatus
from app.models.candidate import Candidate
from app.models.job import Job
from app.models.pipeline import (
    ApplicationInterviewerAssignment,
    ApplicationNote,
    ApplicationStageHistory,
)
from app.models.user import User, UserRole, UserStatus
from app.schemas.application import ApplicationRead
from app.schemas.common import PaginatedResponse
from app.schemas.pipeline import (
    ApplicationNoteCreate,
    ApplicationNoteRead,
    InterviewerAssignmentRead,
    PipelineCountsRead,
    PipelineStageCount,
    StageHistoryRead,
    StageTransitionRequest,
)
from app.services.notifications import add_candidate_notification

MANAGER_ROLES = (UserRole.ADMIN, UserRole.RECRUITER)
PipelineSort = Literal["applied_at", "updated_at", "status", "candidate_name", "job_title"]


def _organization_id(user: User) -> str:
    if user.organization_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An organization must be assigned before accessing the hiring pipeline",
        )
    return user.organization_id


def _base_application_query(user: User) -> Select:
    statement = select(Application).join(Application.candidate).join(Application.job)
    if user.role in MANAGER_ROLES:
        statement = statement.where(Application.organization_id == _organization_id(user))
    elif user.role == UserRole.CANDIDATE:
        statement = statement.where(Candidate.user_id == user.id)
    elif user.role == UserRole.INTERVIEWER:
        organization_id = _organization_id(user)
        statement = statement.join(
            ApplicationInterviewerAssignment,
            (ApplicationInterviewerAssignment.application_id == Application.id)
            & (ApplicationInterviewerAssignment.organization_id == Application.organization_id),
        ).where(
            ApplicationInterviewerAssignment.organization_id == organization_id,
            ApplicationInterviewerAssignment.interviewer_user_id == user.id,
        )
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    return statement.where(Candidate.deleted_at.is_(None))


def _manager_application(db: Session, user: User, application_id: str) -> Application:
    if user.role not in MANAGER_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    application = db.scalar(
        _base_application_query(user)
        .where(Application.id == application_id)
        .options(joinedload(Application.job), joinedload(Application.candidate))
    )
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found")
    return application


def _visible_application(db: Session, user: User, application_id: str) -> Application:
    application = db.scalar(
        _base_application_query(user)
        .where(Application.id == application_id)
        .options(joinedload(Application.job), joinedload(Application.candidate))
    )
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found")
    return application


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


def _apply_date_filters(
    statement: Select,
    applied_from: date | None,
    applied_to: date | None,
) -> Select:
    if applied_from is not None:
        statement = statement.where(
            Application.applied_at >= datetime.combine(applied_from, time.min, tzinfo=timezone.utc)
        )
    if applied_to is not None:
        statement = statement.where(
            Application.applied_at
            < datetime.combine(applied_to + timedelta(days=1), time.min, tzinfo=timezone.utc)
        )
    return statement


def list_pipeline_applications(
    db: Session,
    user: User,
    *,
    page: int,
    page_size: int,
    job_id: str | None,
    stage: ApplicationStatus | None,
    applied_from: date | None,
    applied_to: date | None,
    sort_by: PipelineSort,
    sort_order: Literal["asc", "desc"],
) -> PaginatedResponse[ApplicationRead]:
    if applied_from is not None and applied_to is not None and applied_from > applied_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="applied_from must be on or before applied_to",
        )
    statement = _apply_date_filters(
        _base_application_query(user),
        applied_from,
        applied_to,
    )
    if job_id is not None:
        statement = statement.where(Application.job_id == job_id)
    if stage is not None:
        statement = statement.where(Application.status == stage)

    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    order_column = {
        "applied_at": Application.applied_at,
        "updated_at": Application.updated_at,
        "status": Application.status,
        "candidate_name": Candidate.full_name,
        "job_title": Job.title,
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


def get_pipeline_application(db: Session, user: User, application_id: str) -> ApplicationRead:
    return _read(_visible_application(db, user, application_id))


def transition_application(
    db: Session,
    user: User,
    application_id: str,
    payload: StageTransitionRequest,
) -> ApplicationRead:
    application = _manager_application(db, user, application_id)
    application = db.scalar(
        select(Application)
        .where(
            Application.id == application.id,
            Application.organization_id == _organization_id(user),
        )
        .with_for_update(of=Application)
        .options(joinedload(Application.job), joinedload(Application.candidate))
    )
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found")
    if application.status == ApplicationStatus.WITHDRAWN:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Withdrawn applications cannot be moved through the hiring pipeline",
        )
    if application.status in (ApplicationStatus.HIRED, ApplicationStatus.REJECTED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Terminal applications cannot be moved to another stage",
        )
    if application.status == payload.stage:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Application is already in the requested stage",
        )
    allowed_next = {
        ApplicationStatus.APPLIED: {ApplicationStatus.SCREENING, ApplicationStatus.REJECTED},
        ApplicationStatus.SCREENING: {ApplicationStatus.INTERVIEW, ApplicationStatus.REJECTED},
        ApplicationStatus.INTERVIEW: {ApplicationStatus.OFFER, ApplicationStatus.REJECTED},
        ApplicationStatus.OFFER: {ApplicationStatus.HIRED, ApplicationStatus.REJECTED},
    }
    if payload.stage not in allowed_next.get(application.status, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invalid hiring pipeline stage transition",
        )
    if payload.stage == ApplicationStatus.REJECTED and not payload.reason:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A rejection reason is required",
        )

    previous_stage = application.status
    changed_at = datetime.now(timezone.utc)
    application.status = payload.stage
    application.updated_at = changed_at
    db.add(
        ApplicationStageHistory(
            organization_id=application.organization_id,
            application_id=application.id,
            previous_stage=previous_stage,
            new_stage=payload.stage,
            changed_by_user_id=user.id,
            changed_at=changed_at,
            reason=payload.reason,
        )
    )
    add_candidate_notification(
        db,
        application.candidate,
        notification_type="application_stage_changed",
        title="Application status updated",
        message=f"Your application for {application.job.title} moved to {payload.stage.value}.",
        application_id=application.id,
    )
    db.commit()
    return _read(_visible_application(db, user, application.id))


def list_stage_history(
    db: Session,
    user: User,
    application_id: str,
    *,
    page: int,
    page_size: int,
) -> PaginatedResponse[StageHistoryRead]:
    application = _visible_application(db, user, application_id)
    statement = select(ApplicationStageHistory).where(
        ApplicationStageHistory.organization_id == application.organization_id,
        ApplicationStageHistory.application_id == application.id,
    )
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    events = db.scalars(
        statement.order_by(ApplicationStageHistory.changed_at, ApplicationStageHistory.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    can_view_reason = user.role in MANAGER_ROLES
    items = [
        StageHistoryRead.model_validate(event).model_copy(
            update={
                "changed_by_user_id": event.changed_by_user_id if can_view_reason else None,
                "reason": event.reason if can_view_reason else None,
            }
        )
        for event in events
    ]
    return PaginatedResponse.build(items, total, page, page_size)


def list_application_notes(
    db: Session,
    user: User,
    application_id: str,
    *,
    page: int,
    page_size: int,
) -> PaginatedResponse[ApplicationNoteRead]:
    application = _manager_application(db, user, application_id)
    statement = select(ApplicationNote).where(
        ApplicationNote.organization_id == application.organization_id,
        ApplicationNote.application_id == application.id,
    )
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    notes = db.scalars(
        statement.order_by(ApplicationNote.created_at.desc(), ApplicationNote.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse.build(
        [ApplicationNoteRead.model_validate(note) for note in notes],
        total,
        page,
        page_size,
    )


def add_application_note(
    db: Session,
    user: User,
    application_id: str,
    payload: ApplicationNoteCreate,
) -> ApplicationNoteRead:
    application = _manager_application(db, user, application_id)
    note = ApplicationNote(
        organization_id=application.organization_id,
        application_id=application.id,
        author_user_id=user.id,
        content=payload.content,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return ApplicationNoteRead.model_validate(note)


def pipeline_counts(
    db: Session,
    user: User,
    *,
    job_id: str | None,
    applied_from: date | None,
    applied_to: date | None,
) -> PipelineCountsRead:
    if user.role not in MANAGER_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    if applied_from is not None and applied_to is not None and applied_from > applied_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="applied_from must be on or before applied_to",
        )
    organization_id = _organization_id(user)
    if job_id is not None:
        job_exists = db.scalar(
            select(Job.id).where(
                Job.id == job_id,
                Job.organization_id == organization_id,
            )
        )
        if job_exists is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    count_statement = _apply_date_filters(
        select(Application.status, func.count(Application.id)).where(
            Application.organization_id == organization_id
        ),
        applied_from,
        applied_to,
    )
    if job_id is not None:
        count_statement = count_statement.where(Application.job_id == job_id)
    rows = db.execute(count_statement.group_by(Application.status)).all()
    counts_by_stage = {stage: count for stage, count in rows}
    counts = [
        PipelineStageCount(stage=stage, count=counts_by_stage.get(stage, 0))
        for stage in ApplicationStatus
    ]
    return PipelineCountsRead(total=sum(item.count for item in counts), counts=counts)


def list_interviewer_assignments(
    db: Session,
    user: User,
    application_id: str,
) -> list[InterviewerAssignmentRead]:
    application = _manager_application(db, user, application_id)
    assignments = db.scalars(
        select(ApplicationInterviewerAssignment)
        .where(
            ApplicationInterviewerAssignment.organization_id == application.organization_id,
            ApplicationInterviewerAssignment.application_id == application.id,
        )
        .order_by(ApplicationInterviewerAssignment.assigned_at)
    ).all()
    return [InterviewerAssignmentRead.model_validate(item) for item in assignments]


def assign_interviewer(
    db: Session,
    user: User,
    application_id: str,
    interviewer_user_id: str,
) -> InterviewerAssignmentRead:
    application = _manager_application(db, user, application_id)
    interviewer = db.scalar(
        select(User).where(
            User.id == interviewer_user_id,
            User.organization_id == application.organization_id,
            User.role == UserRole.INTERVIEWER,
            User.status == UserStatus.ACTIVE,
        )
    )
    if interviewer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interviewer not found")
    existing = db.get(
        ApplicationInterviewerAssignment,
        (application.organization_id, application.id, interviewer.id),
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Interviewer is already assigned to this application",
        )
    assignment = ApplicationInterviewerAssignment(
        organization_id=application.organization_id,
        application_id=application.id,
        interviewer_user_id=interviewer.id,
        assigned_by_user_id=user.id,
    )
    db.add(assignment)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Interviewer is already assigned to this application",
        ) from exc
    db.refresh(assignment)
    return InterviewerAssignmentRead.model_validate(assignment)


def revoke_interviewer(
    db: Session,
    user: User,
    application_id: str,
    interviewer_user_id: str,
) -> None:
    application = _manager_application(db, user, application_id)
    assignment = db.get(
        ApplicationInterviewerAssignment,
        (application.organization_id, application.id, interviewer_user_id),
    )
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interviewer assignment not found")
    db.delete(assignment)
    db.commit()
