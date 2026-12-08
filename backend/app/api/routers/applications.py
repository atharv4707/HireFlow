from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.application import ApplicationSource, ApplicationStatus
from app.models.user import User, UserRole
from app.schemas.application import ApplicationRead, PublicApplicationCreate, RecruiterApplicationCreate
from app.schemas.common import PaginatedResponse
from app.services import applications as application_service

router = APIRouter(tags=["applications"])
public_router = APIRouter(prefix="/public/jobs", tags=["public careers"])
MANAGER_ROLES = (UserRole.ADMIN, UserRole.RECRUITER)
APPLICATION_ROLES = (*MANAGER_ROLES, UserRole.CANDIDATE)
ApplicationSortParam = Literal[
    "applied_at", "created_at", "updated_at", "candidate_name", "job_title", "status"
]


def _raise_conflict(exc: IntegrityError) -> None:
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="An application already exists for this candidate and job",
    ) from exc


@public_router.post(
    "/{job_id}/applications",
    response_model=ApplicationRead,
    status_code=status.HTTP_201_CREATED,
)
def submit_public_application(
    job_id: str,
    payload: PublicApplicationCreate = Body(
        openapi_examples={
            "candidate_application": {
                "summary": "Candidate applies to an open job",
                "value": {"cover_letter": "I am excited to contribute to the team."},
            }
        }
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.CANDIDATE)),
) -> ApplicationRead:
    """Apply to an open public job using the authenticated candidate's linked tenant profile."""
    try:
        return application_service.submit_public_application(db, current_user, job_id, payload)
    except IntegrityError as exc:
        db.rollback()
        _raise_conflict(exc)


@router.post(
    "/applications",
    response_model=ApplicationRead,
    status_code=status.HTTP_201_CREATED,
)
def create_application_for_candidate(
    payload: RecruiterApplicationCreate = Body(
        openapi_examples={
            "recruiter_referral": {
                "summary": "Recruiter records a referral",
                "value": {
                    "job_id": "job-uuid",
                    "candidate_id": "candidate-uuid",
                    "source": "referral",
                    "cover_letter": "Referred by the engineering team.",
                },
            }
        }
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> ApplicationRead:
    """Create an application on behalf of a same-organization candidate and open job."""
    try:
        return application_service.create_application_for_candidate(db, current_user, payload)
    except IntegrityError as exc:
        db.rollback()
        _raise_conflict(exc)


@router.get("/applications", response_model=PaginatedResponse[ApplicationRead])
def list_applications(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=255),
    job_id: str | None = Query(default=None, max_length=36),
    candidate_id: str | None = Query(default=None, max_length=36),
    application_status: ApplicationStatus | None = Query(default=None, alias="status"),
    source: ApplicationSource | None = None,
    sort_by: ApplicationSortParam = "applied_at",
    sort_order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*APPLICATION_ROLES)),
) -> PaginatedResponse[ApplicationRead]:
    """List tenant applications for Admin/Recruiter, or only the caller's applications for Candidate."""
    return application_service.list_applications(
        db,
        current_user,
        page=page,
        page_size=page_size,
        search=search,
        job_id=job_id,
        candidate_id=candidate_id,
        application_status=application_status,
        source=source,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/applications/{application_id}", response_model=ApplicationRead)
def read_application(
    application_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*APPLICATION_ROLES)),
) -> ApplicationRead:
    """Read an application in the caller's organization, or the candidate's own application."""
    return application_service.get_application(db, current_user, application_id)


@router.post("/applications/{application_id}/withdraw", response_model=ApplicationRead)
def withdraw_application(
    application_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.CANDIDATE)),
) -> ApplicationRead:
    """Withdraw the authenticated candidate's active application."""
    return application_service.withdraw_application(db, current_user, application_id)


@router.get("/jobs/{job_id}/applications", response_model=PaginatedResponse[ApplicationRead])
def list_job_applications(
    job_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=255),
    application_status: ApplicationStatus | None = Query(default=None, alias="status"),
    sort_by: ApplicationSortParam = "applied_at",
    sort_order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> PaginatedResponse[ApplicationRead]:
    """List applications for a job belonging to the caller's organization."""
    return application_service.list_job_applications(
        db,
        current_user,
        job_id,
        page=page,
        page_size=page_size,
        search=search,
        application_status=application_status,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/candidates/{candidate_id}/applications", response_model=PaginatedResponse[ApplicationRead])
def list_candidate_applications(
    candidate_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    application_status: ApplicationStatus | None = Query(default=None, alias="status"),
    sort_by: ApplicationSortParam = "applied_at",
    sort_order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*APPLICATION_ROLES)),
) -> PaginatedResponse[ApplicationRead]:
    """List a candidate's applications; Candidate role may request only its own candidate profile."""
    return application_service.list_candidate_applications(
        db,
        current_user,
        candidate_id,
        page=page,
        page_size=page_size,
        application_status=application_status,
        sort_by=sort_by,
        sort_order=sort_order,
    )
