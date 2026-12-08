from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.security import create_access_token, create_refresh_token, hash_password
from app.db.session import get_db
from app.models.candidate import Candidate
from app.models.user import User, UserRole, UserStatus
from app.schemas.auth import UserResponse
from app.schemas.candidate import CandidateCreate, CandidateDetail
from app.schemas.onboarding import (
    CandidatePortalRegistrationRequest,
    CandidatePortalRegistrationResponse,
)
from app.services import candidates as candidate_service
from app.services.organizations import get_public_organization

router = APIRouter(tags=["candidate onboarding"])


def _registration_response(
    user: User,
    candidate: CandidateDetail | None,
    *,
    profile_link_pending: bool,
) -> CandidatePortalRegistrationResponse:
    return CandidatePortalRegistrationResponse(
        access_token=create_access_token(user.id, user.role.value),
        refresh_token=create_refresh_token(user.id),
        user=UserResponse.model_validate(user),
        candidate=candidate,
        profile_link_pending=profile_link_pending,
    )


@router.post(
    "/public/organizations/{public_slug}/candidate-registration",
    response_model=CandidatePortalRegistrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_candidate_for_portal(
    public_slug: str,
    payload: CandidatePortalRegistrationRequest = Body(
        openapi_examples={
            "candidate_portal_registration": {
                "summary": "Register from an organization's public careers portal",
                "value": {
                    "full_name": "Avery Parker",
                    "email": "avery@example.com",
                    "password": "StrongPass123!",
                    "location": "Pune",
                    "skills": [{"name": "Python"}],
                },
            }
        }
    ),
    db: Session = Depends(get_db),
) -> CandidatePortalRegistrationResponse:
    """Create a global candidate account and a tenant profile from an organization's public portal."""
    organization = get_public_organization(db, public_slug)
    normalized_email = str(payload.email).casefold()
    existing_user = db.scalar(select(User.id).where(User.email == normalized_email))
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists; sign in to continue",
        )

    existing_profile = db.scalar(
        select(Candidate).where(
            Candidate.organization_id == organization.id,
            Candidate.normalized_email == normalized_email,
        )
    )
    if existing_profile is not None and (
        existing_profile.user_id is not None or existing_profile.deleted_at is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A candidate profile already exists or is inactive; contact organization staff",
        )

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=UserRole.CANDIDATE,
        status=UserStatus.ACTIVE,
    )
    db.add(user)
    try:
        db.flush()
        if existing_profile is not None:
            db.commit()
            return _registration_response(user, None, profile_link_pending=True)

        profile_values = payload.model_dump(exclude={"full_name", "email", "password"})
        candidate_payload = CandidateCreate(
            name=payload.full_name,
            email=payload.email,
            **profile_values,
        )
        candidate = candidate_service.create_candidate_for_organization(
            db, user, organization, candidate_payload
        )
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account or candidate profile with this email already exists",
        ) from exc
    return _registration_response(user, candidate, profile_link_pending=False)


@router.post(
    "/public/organizations/{public_slug}/candidate-profile",
    response_model=CandidateDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_candidate_profile_for_portal(
    public_slug: str,
    payload: CandidateCreate = Body(
        openapi_examples={
            "candidate_profile": {
                "summary": "Create a profile for an existing candidate account",
                "value": {
                    "name": "Avery Parker",
                    "email": "avery@example.com",
                    "location": "Pune",
                    "skills": [{"name": "Python"}],
                },
            }
        }
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.CANDIDATE)),
) -> CandidateDetail:
    """Create the authenticated candidate's profile in the organization identified by slug."""
    organization = get_public_organization(db, public_slug)
    try:
        return candidate_service.create_candidate_for_organization(
            db, current_user, organization, payload
        )
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Candidate profile conflicts with an existing organization profile",
        ) from exc
