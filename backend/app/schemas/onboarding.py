from pydantic import EmailStr, Field, field_validator

from app.schemas.auth import AuthResponse
from app.schemas.candidate import CandidateDetail, CandidateProfileFields


class CandidatePortalRegistrationRequest(CandidateProfileFields):
    full_name: str = Field(min_length=2, max_length=255)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Full name must contain at least two non-whitespace characters")
        return value


class CandidatePortalRegistrationResponse(AuthResponse):
    candidate: CandidateDetail | None
    profile_link_pending: bool
