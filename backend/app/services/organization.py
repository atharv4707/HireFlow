from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.organization import Organization
from app.models.user import User, UserRole, UserStatus
from app.schemas.organization import (
    OrganizationRead,
    OrganizationUpdate,
    OrganizationUserCreate,
    OrganizationUserRead,
)


def _organization(db: Session, user: User) -> Organization:
    if user.organization_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An organization must be assigned to access workspace settings",
        )
    organization = db.get(Organization, user.organization_id)
    if organization is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    return organization


def get_organization(db: Session, user: User) -> OrganizationRead:
    return OrganizationRead.model_validate(_organization(db, user))


def update_organization(
    db: Session,
    user: User,
    request: OrganizationUpdate,
) -> OrganizationRead:
    organization = _organization(db, user)
    for field in request.model_fields_set:
        value = getattr(request, field)
        if field == "name" and value is not None:
            value = value.strip()
            if len(value) < 2:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Organization name must contain at least two characters",
                )
        elif field == "website" and value is not None:
            value = str(value)
            if len(value) > 500:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Organization website must be at most 500 characters",
                )
        elif isinstance(value, str):
            value = value.strip() or None
        setattr(organization, field, value)
    db.commit()
    db.refresh(organization)
    return OrganizationRead.model_validate(organization)


def list_organization_users(db: Session, user: User) -> list[OrganizationUserRead]:
    organization = _organization(db, user)
    rows = db.scalars(
        select(User)
        .where(
            User.organization_id == organization.id,
            User.role != UserRole.CANDIDATE,
        )
        .order_by(User.role, User.full_name, User.email)
    ).all()
    return [OrganizationUserRead.model_validate(row) for row in rows]


def create_organization_user(
    db: Session,
    actor: User,
    request: OrganizationUserCreate,
) -> OrganizationUserRead:
    organization = _organization(db, actor)
    email = str(request.email).casefold()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")

    member = User(
        organization_id=organization.id,
        email=email,
        full_name=request.full_name,
        password_hash=hash_password(request.password),
        role=request.role,
        status=UserStatus.ACTIVE,
    )
    db.add(member)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists") from exc
    db.refresh(member)
    return OrganizationUserRead.model_validate(member)
