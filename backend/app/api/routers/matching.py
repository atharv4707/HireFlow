from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.application import ApplicationStatus
from app.models.user import User, UserRole
from app.schemas.common import PaginatedResponse
from app.schemas.matching import JobCandidateMatchRead
from app.services.matching import rank_job_applications

router = APIRouter(prefix="/jobs", tags=["matching"])


@router.get("/{job_id}/matches", response_model=PaginatedResponse[JobCandidateMatchRead])
def list_job_matches(
    job_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    minimum_score: int | None = Query(default=None, ge=0, le=100),
    maximum_score: int | None = Query(default=None, ge=0, le=100),
    stage: ApplicationStatus | None = None,
    skill: str | None = Query(default=None, min_length=1, max_length=100),
    location: str | None = Query(default=None, max_length=255),
    min_experience: float | None = Query(default=None, ge=0, le=80),
    max_experience: float | None = Query(default=None, ge=0, le=80),
    max_notice_period_days: int | None = Query(default=None, ge=0, le=365),
    education: str | None = Query(default=None, max_length=255),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER)),
) -> PaginatedResponse[JobCandidateMatchRead]:
    """Rank non-withdrawn applicants for a job using explainable profile/JD signals."""
    if minimum_score is not None and maximum_score is not None and minimum_score > maximum_score:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="minimum_score must not exceed maximum_score",
        )
    if min_experience is not None and max_experience is not None and min_experience > max_experience:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="min_experience must not exceed max_experience",
        )
    return rank_job_applications(
        db,
        current_user,
        job_id,
        page=page,
        page_size=page_size,
        minimum_score=minimum_score,
        maximum_score=maximum_score,
        stage=stage,
        skill=skill,
        location=location,
        min_experience=min_experience,
        max_experience=max_experience,
        max_notice_period_days=max_notice_period_days,
        education=education,
    )
