from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.candidate import (
    CandidateAccountLinkRequest,
    CandidateCreate,
    CandidateDetail,
    CandidateListItem,
    CandidateNoteCreate,
    CandidateNoteRead,
    CandidateNoteUpdate,
    CandidateTagCreate,
    CandidateTagRead,
    CandidateUpdate,
)
from app.schemas.common import PaginatedResponse
from app.services import candidates as candidate_service

router = APIRouter(prefix="/candidates", tags=["candidates"])
ALL_CANDIDATE_ROLES = (UserRole.ADMIN, UserRole.RECRUITER, UserRole.INTERVIEWER, UserRole.CANDIDATE)
MANAGER_ROLES = (UserRole.ADMIN, UserRole.RECRUITER)


def _raise_conflict(exc: IntegrityError) -> None:
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Candidate data conflicts with an existing record",
    ) from exc


@router.post("", response_model=CandidateDetail, status_code=status.HTTP_201_CREATED)
def create_candidate(
    payload: CandidateCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER, UserRole.CANDIDATE)),
) -> CandidateDetail:
    """Create a tenant candidate profile, or the authenticated candidate's own profile."""
    try:
        return candidate_service.create_candidate(db, current_user, payload)
    except IntegrityError as exc:
        db.rollback()
        _raise_conflict(exc)


@router.get("", response_model=PaginatedResponse[CandidateListItem])
def list_candidates(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=255),
    skill: str | None = Query(default=None, max_length=100),
    location: str | None = Query(default=None, max_length=255),
    min_experience: float | None = Query(default=None, ge=0, le=80),
    max_experience: float | None = Query(default=None, ge=0, le=80),
    education: str | None = Query(default=None, max_length=255),
    sort_by: Literal["created_at", "updated_at", "name", "email", "location", "experience_years"] = "created_at",
    sort_order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ALL_CANDIDATE_ROLES)),
) -> PaginatedResponse[CandidateListItem]:
    """Search and filter organization candidates; candidate accounts see only their own profile."""
    if min_experience is not None and max_experience is not None and min_experience > max_experience:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="min_experience must not exceed max_experience",
        )
    return candidate_service.list_candidates(
        db,
        current_user,
        page=page,
        page_size=page_size,
        search=search,
        skill=skill,
        location=location,
        min_experience=min_experience,
        max_experience=max_experience,
        education=education,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/{candidate_id}", response_model=CandidateDetail)
def read_candidate(
    candidate_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ALL_CANDIDATE_ROLES)),
) -> CandidateDetail:
    """Read a tenant candidate profile or the authenticated candidate's own profile."""
    return candidate_service.get_candidate(db, current_user, candidate_id)


@router.patch("/{candidate_id}", response_model=CandidateDetail)
def update_candidate(
    candidate_id: str,
    payload: CandidateUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ALL_CANDIDATE_ROLES)),
) -> CandidateDetail:
    """Update an organization candidate profile or the authenticated candidate's own profile."""
    try:
        return candidate_service.update_candidate(db, current_user, candidate_id, payload)
    except IntegrityError as exc:
        db.rollback()
        _raise_conflict(exc)


@router.delete("/{candidate_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_candidate(
    candidate_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> Response:
    """Soft-delete a tenant candidate profile."""
    candidate_service.delete_candidate(db, current_user, candidate_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{candidate_id}/link-account", response_model=CandidateDetail)
def link_candidate_account(
    candidate_id: str,
    payload: CandidateAccountLinkRequest = Body(
        openapi_examples={
            "staff_verified_link": {
                "summary": "Link a candidate account after staff verification",
                "value": {"email": "avery@example.com"},
            }
        }
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> CandidateDetail:
    """Staff-verify and link an unlinked same-organization profile to a candidate account."""
    try:
        return candidate_service.link_candidate_account(
            db, current_user, candidate_id, str(payload.email)
        )
    except IntegrityError as exc:
        db.rollback()
        _raise_conflict(exc)


@router.get("/{candidate_id}/notes", response_model=PaginatedResponse[CandidateNoteRead])
def list_candidate_notes(
    candidate_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> PaginatedResponse[CandidateNoteRead]:
    """List non-deleted recruiter notes for a tenant candidate."""
    return candidate_service.list_notes(db, current_user, candidate_id, page, page_size)


@router.post(
    "/{candidate_id}/notes",
    response_model=CandidateNoteRead,
    status_code=status.HTTP_201_CREATED,
)
def create_candidate_note(
    candidate_id: str,
    payload: CandidateNoteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> CandidateNoteRead:
    """Add a note to a tenant candidate profile."""
    return candidate_service.create_note(db, current_user, candidate_id, payload)


@router.patch("/{candidate_id}/notes/{note_id}", response_model=CandidateNoteRead)
def update_candidate_note(
    candidate_id: str,
    note_id: str,
    payload: CandidateNoteUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> CandidateNoteRead:
    """Edit a note as its author or an organization admin."""
    return candidate_service.update_note(db, current_user, candidate_id, note_id, payload)


@router.delete("/{candidate_id}/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_candidate_note(
    candidate_id: str,
    note_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> Response:
    """Soft-delete a note as its author or an organization admin."""
    candidate_service.delete_note(db, current_user, candidate_id, note_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{candidate_id}/tags",
    response_model=CandidateTagRead,
    status_code=status.HTTP_201_CREATED,
)
def add_candidate_tag(
    candidate_id: str,
    payload: CandidateTagCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> CandidateTagRead:
    """Add a normalized tag to a candidate; adding an existing tag is idempotent."""
    try:
        return candidate_service.add_tag(db, current_user, candidate_id, payload)
    except IntegrityError as exc:
        db.rollback()
        _raise_conflict(exc)


@router.delete("/{candidate_id}/tags/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_candidate_tag(
    candidate_id: str,
    tag_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*MANAGER_ROLES)),
) -> Response:
    """Remove a tag from a tenant candidate."""
    candidate_service.remove_tag(db, current_user, candidate_id, tag_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
