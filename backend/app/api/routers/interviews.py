from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.interview import InterviewStatus
from app.models.user import User, UserRole
from app.schemas.common import PaginatedResponse
from app.schemas.interview import (
    InterviewCreate,
    InterviewFeedbackCreate,
    InterviewFeedbackRead,
    InterviewRead,
    InterviewUpdate,
)
from app.services.interviews import (
    create_interview,
    get_interview,
    list_feedback,
    list_interviews,
    save_feedback,
    update_interview,
)

router = APIRouter(prefix="/interviews", tags=["interviews"])


@router.get("", response_model=PaginatedResponse[InterviewRead])
def get_interviews(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    status_filter: InterviewStatus | None = Query(default=None, alias="status"),
    starts_after: datetime | None = None,
    starts_before: datetime | None = None,
    sort_order: Literal["asc", "desc"] = "asc",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_interviews(
        db,
        current_user,
        page=page,
        page_size=page_size,
        status_filter=status_filter,
        starts_after=starts_after,
        starts_before=starts_before,
        sort_order=sort_order,
    )


@router.post(
    "",
    response_model=InterviewRead,
    status_code=status.HTTP_201_CREATED,
)
def post_interview(
    request: InterviewCreate,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER)),
    db: Session = Depends(get_db),
):
    return create_interview(db, current_user, request)


@router.get("/{interview_id}", response_model=InterviewRead)
def get_interview_detail(
    interview_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_interview(db, current_user, interview_id)


@router.patch("/{interview_id}", response_model=InterviewRead)
def patch_interview(
    interview_id: str,
    request: InterviewUpdate,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER)),
    db: Session = Depends(get_db),
):
    return update_interview(db, current_user, interview_id, request)


@router.get(
    "/{interview_id}/feedback",
    response_model=list[InterviewFeedbackRead],
)
def get_interview_feedback(
    interview_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_feedback(db, current_user, interview_id)


@router.post(
    "/{interview_id}/feedback",
    response_model=InterviewFeedbackRead,
)
def post_interview_feedback(
    interview_id: str,
    request: InterviewFeedbackCreate,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN, UserRole.RECRUITER, UserRole.INTERVIEWER)
    ),
    db: Session = Depends(get_db),
):
    return save_feedback(db, current_user, interview_id, request)
