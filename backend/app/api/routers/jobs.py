from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.job import EmploymentType, JobStatus
from app.models.user import User, UserRole
from app.schemas.common import PaginatedResponse
from app.schemas.job import JobCreate, JobDetail, JobListItem, JobUpdate
from app.services import jobs as job_service

router = APIRouter(prefix="/jobs", tags=["jobs"])
public_router = APIRouter(prefix="/public/jobs", tags=["public careers"])
organization_public_router = APIRouter(prefix="/public/organizations", tags=["public careers"])


@router.post("", response_model=JobDetail, status_code=status.HTTP_201_CREATED)
def create_job(
    payload: JobCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER)),
) -> JobDetail:
    """Create a job in the authenticated user's organization."""
    try:
        return job_service.create_job(db, current_user, payload)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Job conflicts with existing data") from exc


@router.get("", response_model=PaginatedResponse[JobListItem])
def list_jobs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=255),
    status_filter: JobStatus | None = Query(default=None, alias="status"),
    location: str | None = Query(default=None, max_length=255),
    employment_type: EmploymentType | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER)),
) -> PaginatedResponse[JobListItem]:
    """List organization jobs with pagination and optional search/status/location filters."""
    return job_service.list_jobs(
        db,
        current_user,
        page=page,
        page_size=page_size,
        search=search,
        job_status=status_filter,
        location=location,
        employment_type=employment_type,
    )


@router.get("/{job_id}", response_model=JobDetail)
def read_job(
    job_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER)),
) -> JobDetail:
    """Read a job only when it belongs to the caller's organization."""
    return job_service.get_job(db, current_user, job_id)


@router.patch("/{job_id}", response_model=JobDetail)
def update_job(
    job_id: str,
    payload: JobUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER)),
) -> JobDetail:
    """Partially update a job belonging to the caller's organization."""
    return job_service.update_job(db, current_user, job_id, payload)


@router.delete("/{job_id}", response_model=JobDetail)
def delete_job(
    job_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER)),
) -> JobDetail:
    """Close a job without deleting its record or associated history."""
    return job_service.close_job(db, current_user, job_id)


@public_router.get("", response_model=PaginatedResponse[JobListItem])
def list_public_jobs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=255),
    location: str | None = Query(default=None, max_length=255),
    employment_type: EmploymentType | None = None,
    db: Session = Depends(get_db),
) -> PaginatedResponse[JobListItem]:
    """List open career opportunities without authentication."""
    return job_service.list_public_jobs(
        db,
        page=page,
        page_size=page_size,
        search=search,
        location=location,
        employment_type=employment_type,
    )


@public_router.get("/{job_id}", response_model=JobDetail)
def read_public_job(job_id: str, db: Session = Depends(get_db)) -> JobDetail:
    """Read an open career opportunity without authentication."""
    return job_service.get_public_job(db, job_id)


@organization_public_router.get(
    "/{public_slug}/jobs",
    response_model=PaginatedResponse[JobListItem],
)
def list_organization_public_jobs(
    public_slug: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=255),
    location: str | None = Query(default=None, max_length=255),
    employment_type: EmploymentType | None = None,
    db: Session = Depends(get_db),
) -> PaginatedResponse[JobListItem]:
    """List open jobs from the organization selected by its public slug."""
    organization_id = job_service.get_public_organization_id(db, public_slug)
    return job_service.list_public_jobs(
        db,
        page=page,
        page_size=page_size,
        search=search,
        location=location,
        employment_type=employment_type,
        organization_id=organization_id,
    )


@organization_public_router.get(
    "/{public_slug}/jobs/{job_id}",
    response_model=JobDetail,
)
def read_organization_public_job(
    public_slug: str,
    job_id: str,
    db: Session = Depends(get_db),
) -> JobDetail:
    """Read an open job only when it belongs to the selected public organization."""
    return job_service.get_public_job_for_organization(db, public_slug, job_id)
