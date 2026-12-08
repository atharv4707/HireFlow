from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.resume_parsing import (
    ResumeParseApprovalRead,
    ResumeParseApprovalRequest,
    ResumeParseAttemptRead,
    ResumeParseResultRead,
    ResumeParsingStatusRead,
)
from app.services import resume_parsing as parsing_service

router = APIRouter(prefix="/resumes/{resume_id}/parsing", tags=["resume-parsing"])
PARSER_ROLES = (UserRole.ADMIN, UserRole.RECRUITER, UserRole.CANDIDATE)


@router.post("", response_model=ResumeParseAttemptRead, status_code=status.HTTP_202_ACCEPTED)
def start_resume_parsing(
    resume_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*PARSER_ROLES)),
) -> ResumeParseAttemptRead:
    """Queue extraction for an owned resume or a same-organization candidate."""
    return parsing_service.queue_resume_parse(db, current_user, resume_id)


@router.get("", response_model=ResumeParsingStatusRead)
def read_resume_parsing_status(
    resume_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*PARSER_ROLES)),
) -> ResumeParsingStatusRead:
    """Read the processing lifecycle and latest attempt metadata."""
    return parsing_service.get_resume_parse_status(db, current_user, resume_id)


@router.get("/result", response_model=ResumeParseResultRead)
def read_resume_parsing_result(
    resume_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*PARSER_ROLES)),
) -> ResumeParseResultRead:
    """Read validated, reviewable extraction suggestions."""
    return parsing_service.get_resume_parse_result(db, current_user, resume_id)


@router.post(
    "/retry",
    response_model=ResumeParseAttemptRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_resume_parsing(
    resume_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*PARSER_ROLES)),
) -> ResumeParseAttemptRead:
    """Create a new idempotent attempt after a failed parse."""
    return parsing_service.retry_resume_parse(db, current_user, resume_id)


@router.post("/approve", response_model=ResumeParseApprovalRead)
def approve_resume_parsing(
    resume_id: str,
    payload: ResumeParseApprovalRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*PARSER_ROLES)),
) -> ResumeParseApprovalRead:
    """Apply explicitly selected parse fields without replacing existing list sections."""
    try:
        return parsing_service.approve_resume_parse(
            db, current_user, resume_id, payload.fields
        )
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approved candidate data conflicts with an existing profile",
        ) from exc
