from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.application import ApplicationStatus
from app.models.user import User, UserRole
from app.schemas.application import ApplicationRead
from app.schemas.common import PaginatedResponse
from app.schemas.pipeline import (
    ApplicationNoteCreate,
    ApplicationNoteRead,
    InterviewerAssignmentRead,
    PipelineCountsRead,
    StageHistoryRead,
    StageTransitionRequest,
)
from app.services import pipeline as pipeline_service

router = APIRouter(prefix="/pipeline", tags=["hiring pipeline"])
PIPELINE_READ_ROLES = (
    UserRole.ADMIN,
    UserRole.RECRUITER,
    UserRole.INTERVIEWER,
    UserRole.CANDIDATE,
)
MANAGER_ROLES = (UserRole.ADMIN, UserRole.RECRUITER)
PipelineSortParam = Literal[
    "applied_at", "updated_at", "status", "candidate_name", "job_title"
]


@router.get("/applications", response_model=PaginatedResponse[ApplicationRead])
def list_pipeline_applications(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    job_id: str | None = Query(default=None, max_length=36),
    stage: ApplicationStatus | None = None,
    applied_from: date | None = None,
    applied_to: date | None = None,
    sort_by: PipelineSortParam = "applied_at",
    sort_order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*PIPELINE_READ_ROLES)),
) -> PaginatedResponse[ApplicationRead]:
    """List applications in the caller's tenant, own candidate scope, or interviewer assignments."""
    return pipeline_service.list_pipeline_applications(
        db,
        current_user,
        page=page,
        page_size=page_size,
        job_id=job_id,
        stage=stage,
        applied_from=applied_from,
        applied_to=applied_to,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get(
    "/applications/{application_id}",
    response_model=ApplicationRead,
)
def get_pipeline_application(
    application_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*PIPELINE_READ_ROLES)),
) -> ApplicationRead:
    """Read an application in the caller's permitted pipeline scope."""
    return pipeline_service.get_pipeline_application(db, current_user, application_id)


@router.patch(
    "/applications/{application_id}/stage",
    response_model=ApplicationRead,
)
def transition_application(
    application_id: str,
    payload: StageTransitionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> ApplicationRead:
    """Move a same-organization application to a valid next stage."""
    return pipeline_service.transition_application(
        db,
        current_user,
        application_id,
        payload,
    )


@router.get(
    "/applications/{application_id}/history",
    response_model=PaginatedResponse[StageHistoryRead],
)
def list_stage_history(
    application_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*PIPELINE_READ_ROLES)),
) -> PaginatedResponse[StageHistoryRead]:
    """List stage changes; internal reasons are visible only to Admins and Recruiters."""
    return pipeline_service.list_stage_history(
        db,
        current_user,
        application_id,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/applications/{application_id}/notes",
    response_model=PaginatedResponse[ApplicationNoteRead],
)
def list_application_notes(
    application_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> PaginatedResponse[ApplicationNoteRead]:
    """List private recruiter notes for a same-organization application."""
    return pipeline_service.list_application_notes(
        db,
        current_user,
        application_id,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/applications/{application_id}/notes",
    response_model=ApplicationNoteRead,
    status_code=status.HTTP_201_CREATED,
)
def add_application_note(
    application_id: str,
    payload: ApplicationNoteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> ApplicationNoteRead:
    """Add an internal note to a same-organization application."""
    return pipeline_service.add_application_note(
        db,
        current_user,
        application_id,
        payload,
    )


@router.get(
    "/applications/{application_id}/interviewers",
    response_model=list[InterviewerAssignmentRead],
)
def list_interviewer_assignments(
    application_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> list[InterviewerAssignmentRead]:
    """List Interviewers authorized to read the application."""
    return pipeline_service.list_interviewer_assignments(
        db,
        current_user,
        application_id,
    )


@router.post(
    "/applications/{application_id}/interviewers/{user_id}",
    response_model=InterviewerAssignmentRead,
    status_code=status.HTTP_201_CREATED,
)
def assign_interviewer(
    application_id: str,
    user_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> InterviewerAssignmentRead:
    """Authorize a same-organization Interviewer for read-only access to an application."""
    return pipeline_service.assign_interviewer(
        db,
        current_user,
        application_id,
        user_id,
    )


@router.delete(
    "/applications/{application_id}/interviewers/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def revoke_interviewer(
    application_id: str,
    user_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> Response:
    """Revoke an Interviewer's read-only access to an application."""
    pipeline_service.revoke_interviewer(
        db,
        current_user,
        application_id,
        user_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/counts", response_model=PipelineCountsRead)
def get_pipeline_counts(
    job_id: str | None = Query(default=None, max_length=36),
    applied_from: date | None = None,
    applied_to: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> PipelineCountsRead:
    """Return current per-stage application counts for the caller's organization."""
    return pipeline_service.pipeline_counts(
        db,
        current_user,
        job_id=job_id,
        applied_from=applied_from,
        applied_to=applied_to,
    )
