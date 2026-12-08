from datetime import datetime
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.application import Application, ApplicationStatus
from app.models.candidate import Candidate
from app.models.interview import (
    Interview,
    InterviewFeedback,
    InterviewStatus,
    InterviewType,
)
from app.models.job import Job
from app.models.pipeline import ApplicationInterviewerAssignment
from app.models.user import User, UserRole, UserStatus
from app.schemas.common import PaginatedResponse
from app.schemas.interview import (
    InterviewCreate,
    InterviewFeedbackCreate,
    InterviewFeedbackRead,
    InterviewRead,
    InterviewUpdate,
)
from app.services.notifications import (
    add_candidate_notification,
    add_notification,
    notify_organization_managers,
)

MANAGER_ROLES = (UserRole.ADMIN, UserRole.RECRUITER)
InterviewSortOrder = Literal["asc", "desc"]


def _organization_id(user: User) -> str:
    if user.organization_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An organization must be assigned before accessing interviews",
        )
    return user.organization_id


def _base_query() -> Select:
    return (
        select(Interview, Job.title, Candidate.id, Candidate.full_name, User.full_name)
        .join(Application, Application.id == Interview.application_id)
        .join(Job, Job.id == Application.job_id)
        .join(Candidate, Candidate.id == Application.candidate_id)
        .join(User, User.id == Interview.interviewer_user_id)
        .where(Candidate.deleted_at.is_(None))
    )


def _scope_query(statement: Select, user: User) -> Select:
    if user.role in MANAGER_ROLES:
        return statement.where(Interview.organization_id == _organization_id(user))
    if user.role == UserRole.INTERVIEWER:
        organization_id = _organization_id(user)
        return statement.join(
            ApplicationInterviewerAssignment,
            (ApplicationInterviewerAssignment.organization_id == Interview.organization_id)
            & (ApplicationInterviewerAssignment.application_id == Interview.application_id)
            & (ApplicationInterviewerAssignment.interviewer_user_id == user.id),
        ).where(
            Interview.organization_id == organization_id,
            Interview.interviewer_user_id == user.id,
        )
    if user.role == UserRole.CANDIDATE:
        return statement.where(
            Candidate.user_id == user.id,
            Candidate.deleted_at.is_(None),
        )
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")


def _read(row) -> InterviewRead:
    interview, job_title, candidate_id, candidate_name, interviewer_name = row
    return InterviewRead(
        id=interview.id,
        application_id=interview.application_id,
        job_title=job_title,
        candidate_id=candidate_id,
        candidate_name=candidate_name,
        interviewer_user_id=interview.interviewer_user_id,
        interviewer_name=interviewer_name,
        title=interview.title,
        interview_type=interview.interview_type,
        status=interview.status,
        scheduled_start=interview.scheduled_start,
        scheduled_end=interview.scheduled_end,
        timezone=interview.timezone,
        meeting_url=interview.meeting_url,
        location=interview.location,
        created_by_user_id=interview.created_by_user_id,
        created_at=interview.created_at,
        updated_at=interview.updated_at,
    )


def _visible_row(db: Session, user: User, interview_id: str):
    row = db.execute(_scope_query(_base_query(), user).where(Interview.id == interview_id)).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview not found")
    return row


def list_interviews(
    db: Session,
    user: User,
    *,
    page: int,
    page_size: int,
    status_filter: InterviewStatus | None,
    starts_after: datetime | None,
    starts_before: datetime | None,
    sort_order: InterviewSortOrder,
) -> PaginatedResponse[InterviewRead]:
    if any(
        value is not None and value.tzinfo is None
        for value in (starts_after, starts_before)
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Interview date filters must include a timezone",
        )
    if (
        starts_after is not None
        and starts_before is not None
        and starts_after > starts_before
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="starts_after must be on or before starts_before",
        )
    statement = _scope_query(_base_query(), user)
    if status_filter is not None:
        statement = statement.where(Interview.status == status_filter)
    if starts_after is not None:
        statement = statement.where(Interview.scheduled_start >= starts_after)
    if starts_before is not None:
        statement = statement.where(Interview.scheduled_start <= starts_before)
    count_statement = select(func.count()).select_from(statement.order_by(None).subquery())
    total = db.scalar(count_statement) or 0
    ordering = (
        Interview.scheduled_start.asc()
        if sort_order == "asc"
        else Interview.scheduled_start.desc()
    )
    rows = db.execute(
        statement.order_by(ordering, Interview.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return PaginatedResponse.build(
        items=[_read(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_interview(db: Session, user: User, interview_id: str) -> InterviewRead:
    return _read(_visible_row(db, user, interview_id))


def create_interview(
    db: Session,
    user: User,
    request: InterviewCreate,
) -> InterviewRead:
    organization_id = _organization_id(user)
    if user.role not in MANAGER_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    application = db.scalar(
        select(Application).where(
            Application.id == request.application_id,
            Application.organization_id == organization_id,
        )
    )
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found")
    candidate = db.scalar(
        select(Candidate).where(
            Candidate.id == application.candidate_id,
            Candidate.organization_id == organization_id,
            Candidate.deleted_at.is_(None),
        )
    )
    if candidate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found")
    if application.status in (
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.REJECTED,
        ApplicationStatus.HIRED,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot schedule an interview for a withdrawn, rejected, or hired application",
        )
    interviewer = db.scalar(
        select(User).where(
            User.id == request.interviewer_user_id,
            User.organization_id == organization_id,
            User.role == UserRole.INTERVIEWER,
            User.status == UserStatus.ACTIVE,
        )
    )
    if interviewer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interviewer not found")

    assignment = db.get(
        ApplicationInterviewerAssignment,
        (organization_id, application.id, interviewer.id),
    )
    if assignment is None:
        db.add(
            ApplicationInterviewerAssignment(
                organization_id=organization_id,
                application_id=application.id,
                interviewer_user_id=interviewer.id,
                assigned_by_user_id=user.id,
            )
        )
    interview = Interview(
        organization_id=organization_id,
        application_id=application.id,
        interviewer_user_id=interviewer.id,
        created_by_user_id=user.id,
        title=request.title.strip(),
        interview_type=request.interview_type,
        scheduled_start=request.scheduled_start,
        scheduled_end=request.scheduled_end,
        timezone=request.timezone,
        meeting_url=str(request.meeting_url) if request.meeting_url else None,
        location=request.location.strip() if request.location else None,
    )
    db.add(interview)
    try:
        db.flush()
        add_candidate_notification(
            db,
            candidate,
            notification_type="interview_scheduled",
            title="Interview scheduled",
            message=f"{interview.title} for {application.job.title} has been scheduled.",
            application_id=application.id,
            interview_id=interview.id,
        )
        add_notification(
            db,
            organization_id=organization_id,
            recipient_user_id=interviewer.id,
            notification_type="interview_scheduled",
            title="Interview assigned",
            message=f"You are assigned to interview {application.candidate.full_name} for {application.job.title}.",
            application_id=application.id,
            interview_id=interview.id,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Interview could not be scheduled because the record conflicts with existing data",
        ) from exc
    db.refresh(interview)
    return get_interview(db, user, interview.id)


def update_interview(
    db: Session,
    user: User,
    interview_id: str,
    request: InterviewUpdate,
) -> InterviewRead:
    if user.role not in MANAGER_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    row = _visible_row(db, user, interview_id)
    interview = row[0]
    changed = request.model_fields_set
    if not changed:
        return _read(row)
    if interview.status != InterviewStatus.SCHEDULED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Completed or cancelled interviews cannot be changed",
        )
    if "status" in changed and request.status == InterviewStatus.SCHEDULED:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Interview status can only be changed to completed or cancelled",
        )
    start = request.scheduled_start or interview.scheduled_start
    end = request.scheduled_end or interview.scheduled_end
    if end <= start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="scheduled_end must be after scheduled_start",
        )
    interview_type = request.interview_type or interview.interview_type
    meeting_url = (
        str(request.meeting_url)
        if "meeting_url" in changed and request.meeting_url
        else None
        if "meeting_url" in changed
        else interview.meeting_url
    )
    location = (
        request.location.strip()
        if "location" in changed and request.location
        else None
        if "location" in changed
        else interview.location
    )
    if interview_type == InterviewType.VIDEO and meeting_url is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="meeting_url is required for video interviews",
        )
    if interview_type == InterviewType.ONSITE and not location:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="location is required for onsite interviews",
        )

    for field in ("title", "interview_type", "scheduled_start", "scheduled_end", "timezone"):
        if field in changed:
            setattr(interview, field, getattr(request, field))
    interview.meeting_url = meeting_url
    interview.location = location
    if "status" in changed and request.status is not None:
        interview.status = request.status
    if changed:
        candidate = db.get(Candidate, row[2])
        status_text = (
            request.status.value
            if "status" in changed and request.status is not None
            else "updated"
        )
        title = "Interview " + ("cancelled" if status_text == "cancelled" else status_text)
        message = f"{interview.title} for {row[1]} has been {status_text}."
        if candidate is not None:
            add_candidate_notification(
                db,
                candidate,
                notification_type=f"interview_{status_text}",
                title=title,
                message=message,
                application_id=interview.application_id,
                interview_id=interview.id,
            )
        add_notification(
            db,
            organization_id=interview.organization_id,
            recipient_user_id=interview.interviewer_user_id,
            notification_type=f"interview_{status_text}",
            title=title,
            message=message,
            application_id=interview.application_id,
            interview_id=interview.id,
        )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Interview update conflicts with existing data",
        ) from exc
    db.refresh(interview)
    return get_interview(db, user, interview.id)


def save_feedback(
    db: Session,
    user: User,
    interview_id: str,
    request: InterviewFeedbackCreate,
) -> InterviewFeedbackRead:
    if user.role not in (*MANAGER_ROLES, UserRole.INTERVIEWER):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    row = _visible_row(db, user, interview_id)
    interview = row[0]
    if user.role == UserRole.INTERVIEWER and interview.interviewer_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview not found")
    feedback = db.scalar(
        select(InterviewFeedback).where(
            InterviewFeedback.organization_id == interview.organization_id,
            InterviewFeedback.interview_id == interview.id,
            InterviewFeedback.submitted_by_user_id == user.id,
        )
    )
    is_new_feedback = feedback is None
    if is_new_feedback:
        feedback = InterviewFeedback(
            organization_id=interview.organization_id,
            interview_id=interview.id,
            submitted_by_user_id=user.id,
            rating=request.rating,
            content=request.content.strip(),
        )
        db.add(feedback)
    else:
        feedback.rating = request.rating
        feedback.content = request.content.strip()
    if user.role == UserRole.INTERVIEWER and is_new_feedback:
        notify_organization_managers(
            db,
            organization_id=interview.organization_id,
            notification_type="interview_feedback_submitted",
            title="Interview feedback submitted",
            message=f"Feedback is available for {interview.title}.",
            application_id=interview.application_id,
            interview_id=interview.id,
        )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Feedback could not be saved because it conflicts with existing data",
        ) from exc
    db.refresh(feedback)
    return _feedback_read(db, feedback)


def list_feedback(
    db: Session,
    user: User,
    interview_id: str,
) -> list[InterviewFeedbackRead]:
    if user.role not in (*MANAGER_ROLES, UserRole.INTERVIEWER):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    row = _visible_row(db, user, interview_id)
    if user.role == UserRole.INTERVIEWER and row[0].interviewer_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview not found")
    feedback = db.scalars(
        select(InterviewFeedback)
        .where(
            InterviewFeedback.organization_id == row[0].organization_id,
            InterviewFeedback.interview_id == interview_id,
        )
        .order_by(InterviewFeedback.created_at)
    ).all()
    return [_feedback_read(db, item) for item in feedback]


def _feedback_read(db: Session, feedback: InterviewFeedback) -> InterviewFeedbackRead:
    author = db.get(User, feedback.submitted_by_user_id)
    return InterviewFeedbackRead(
        id=feedback.id,
        interview_id=feedback.interview_id,
        submitted_by_user_id=feedback.submitted_by_user_id,
        submitted_by_name=author.full_name if author else "Former user",
        rating=feedback.rating,
        content=feedback.content,
        created_at=feedback.created_at,
        updated_at=feedback.updated_at,
    )
