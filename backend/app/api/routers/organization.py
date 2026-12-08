from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.organization import (
    OrganizationRead,
    OrganizationUpdate,
    OrganizationUserRead,
)
from app.services.organization import (
    get_organization,
    list_organization_users,
    update_organization,
)

router = APIRouter(prefix="/organization", tags=["organization"])


@router.get(
    "",
    response_model=OrganizationRead,
)
def read_organization(
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER)),
    db: Session = Depends(get_db),
):
    return get_organization(db, current_user)


@router.patch(
    "",
    response_model=OrganizationRead,
)
def patch_organization(
    request: OrganizationUpdate,
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    return update_organization(db, current_user, request)


@router.get(
    "/users",
    response_model=list[OrganizationUserRead],
)
def get_organization_users(
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER)),
    db: Session = Depends(get_db),
):
    return list_organization_users(db, current_user)
