from datetime import datetime

from pydantic import AnyHttpUrl, EmailStr, Field, field_validator, model_validator

from app.models.user import UserRole, UserStatus
from app.schemas.common import APIModel


class OrganizationRead(APIModel):
    id: str
    name: str
    public_slug: str
    website: str | None
    industry: str | None
    size: str | None
    address: str | None
    created_at: datetime


class OrganizationUpdate(APIModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    website: AnyHttpUrl | None = None
    industry: str | None = Field(default=None, max_length=100)
    size: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def require_changes(self):
        if not self.model_fields_set:
            raise ValueError("At least one organization field must be provided")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null")
        return self


class OrganizationUserRead(APIModel):
    id: str
    full_name: str
    email: EmailStr
    role: UserRole
    status: UserStatus
    created_at: datetime


class OrganizationUserCreate(APIModel):
    full_name: str = Field(min_length=2, max_length=255)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Full name must contain at least two non-whitespace characters")
        return value

    @field_validator("role")
    @classmethod
    def staff_role_only(cls, value: UserRole) -> UserRole:
        if value not in (UserRole.ADMIN, UserRole.RECRUITER, UserRole.INTERVIEWER):
            raise ValueError("Only Admin, Recruiter, or Interviewer accounts can be provisioned here")
        return value
