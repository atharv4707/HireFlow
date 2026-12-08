from datetime import datetime

from pydantic import Field, field_validator, model_validator

from app.models.application import ApplicationStatus
from app.schemas.common import APIModel


class StageTransitionRequest(APIModel):
    stage: ApplicationStatus
    reason: str | None = Field(default=None, max_length=4000)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def validate_stage_and_rejection_reason(self):
        if self.stage in (ApplicationStatus.APPLIED, ApplicationStatus.WITHDRAWN):
            raise ValueError("The target stage must be a recruiter-managed pipeline stage")
        if self.stage == ApplicationStatus.REJECTED and not self.reason:
            raise ValueError("A rejection reason is required")
        return self


class StageHistoryRead(APIModel):
    id: str
    application_id: str
    previous_stage: ApplicationStatus | None
    new_stage: ApplicationStatus
    changed_by_user_id: str | None
    changed_at: datetime
    reason: str | None


class ApplicationNoteCreate(APIModel):
    content: str = Field(min_length=1, max_length=10_000)

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Note content cannot be blank")
        return value


class ApplicationNoteRead(APIModel):
    id: str
    application_id: str
    author_user_id: str
    content: str
    created_at: datetime


class PipelineStageCount(APIModel):
    stage: ApplicationStatus
    count: int


class PipelineCountsRead(APIModel):
    total: int
    counts: list[PipelineStageCount]


class InterviewerAssignmentRead(APIModel):
    application_id: str
    interviewer_user_id: str
    assigned_by_user_id: str
    assigned_at: datetime
