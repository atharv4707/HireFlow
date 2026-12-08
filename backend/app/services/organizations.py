from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Organization


def get_public_organization(db: Session, public_slug: str) -> Organization:
    organization = db.scalar(
        select(Organization).where(Organization.public_slug == public_slug)
    )
    if organization is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    return organization
