from fastapi import APIRouter, Depends

from app.api.deps import require_roles
from app.models.user import User, UserRole

router = APIRouter(prefix="/rbac", tags=["rbac"])


@router.get("/admin")
def admin_check(current_user: User = Depends(require_roles(UserRole.ADMIN))) -> dict[str, str]:
    return {"allowed": "admin", "user": current_user.email}


@router.get("/recruiting")
def recruiting_check(
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECRUITER, UserRole.INTERVIEWER)),
) -> dict[str, str]:
    return {"allowed": "recruiting", "user": current_user.email}


@router.get("/candidate")
def candidate_check(current_user: User = Depends(require_roles(UserRole.CANDIDATE))) -> dict[str, str]:
    return {"allowed": "candidate", "user": current_user.email}
