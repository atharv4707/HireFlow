from datetime import datetime

from pydantic import AnyHttpUrl, Field, model_validator

from app.models.interview import InterviewStatus, InterviewType
from app.schemas.common import APIModel


class InterviewCreate(APIModel):
    application_id: str = Field(min_length=1, max_length=36)
    interviewer_user_id: str = Field(min_length=1, max_length=36)
    title: str = Field(min_length=2, max_length=255)
    interview_type: InterviewType
    scheduled_start: datetime
    scheduled_end: datetime
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    meeting_url: AnyHttpUrl | None = None
    location: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validate_schedule(self):
        if len(self.title.strip()) < 2:
            raise ValueError("title must contain at least two non-whitespace characters")
        if self.scheduled_start.tzinfo is None or self.scheduled_end.tzinfo is None:
            raise ValueError("scheduled_start and scheduled_end must include a timezone")
        if self.scheduled_end <= self.scheduled_start:
            raise ValueError("scheduled_end must be after scheduled_start")
        if self.meeting_url is not None and len(str(self.meeting_url)) > 2048:
            raise ValueError("meeting_url must be at most 2048 characters")
        if self.interview_type == InterviewType.VIDEO and self.meeting_url is None:
            raise ValueError("meeting_url is required for video interviews")
        if self.interview_type == InterviewType.ONSITE and (
            self.location is None or not self.location.strip()
        ):
            raise ValueError("location is required for onsite interviews")
        return self


class InterviewUpdate(APIModel):
    title: str | None = Field(default=None, min_length=2, max_length=255)
    interview_type: InterviewType | None = None
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    meeting_url: AnyHttpUrl | None = None
    location: str | None = Field(default=None, max_length=255)
    status: InterviewStatus | None = None

    @model_validator(mode="after")
    def validate_schedule_fields(self):
        for field in (
            "title",
            "interview_type",
            "scheduled_start",
            "scheduled_end",
            "timezone",
            "status",
        ):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.title is not None and len(self.title.strip()) < 2:
            raise ValueError("title must contain at least two non-whitespace characters")
        for field in ("scheduled_start", "scheduled_end"):
            value = getattr(self, field)
            if value is not None and value.tzinfo is None:
                raise ValueError(f"{field} must include a timezone")
        if (
            self.scheduled_start is not None
            and self.scheduled_end is not None
            and self.scheduled_end <= self.scheduled_start
        ):
            raise ValueError("scheduled_end must be after scheduled_start")
        if self.meeting_url is not None and len(str(self.meeting_url)) > 2048:
            raise ValueError("meeting_url must be at most 2048 characters")
        return self


class InterviewRead(APIModel):
    id: str
    application_id: str
    job_title: str
    candidate_id: str
    candidate_name: str
    interviewer_user_id: str
    interviewer_name: str
    title: str
    interview_type: InterviewType
    status: InterviewStatus
    scheduled_start: datetime
    scheduled_end: datetime
    timezone: str
    meeting_url: str | None
    location: str | None
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime


class InterviewFeedbackCreate(APIModel):
    rating: int = Field(ge=1, le=5)
    content: str = Field(min_length=1, max_length=8000)

    @model_validator(mode="after")
    def validate_content(self):
        if not self.content.strip():
            raise ValueError("content must contain non-whitespace characters")
        return self


class InterviewFeedbackRead(APIModel):
    id: str
    interview_id: str
    submitted_by_user_id: str
    submitted_by_name: str
    rating: int
    content: str
    created_at: datetime
    updated_at: datetime
