from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.models.application import ApplicationSource, ApplicationStatus
from app.schemas.common import APIModel


class PublicApplicationCreate(APIModel):
    cover_letter: str | None = Field(default=None, max_length=10_000)

    @field_validator("cover_letter")
    @classmethod
    def clean_cover_letter(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class RecruiterApplicationCreate(PublicApplicationCreate):
    job_id: str = Field(min_length=1, max_length=36)
    candidate_id: str = Field(min_length=1, max_length=36)
    source: Literal["recruiter", "referral", "other"] = "recruiter"


class ApplicationRead(APIModel):
    id: str
    job_id: str
    job_title: str
    candidate_id: str
    candidate_name: str
    candidate_email: str
    status: ApplicationStatus
    applied_at: datetime
    cover_letter: str | None
    source: ApplicationSource
    withdrawn_at: datetime | None
    created_at: datetime
    updated_at: datetime
