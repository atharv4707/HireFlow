from decimal import Decimal

from pydantic import Field

from app.models.application import ApplicationStatus
from app.schemas.common import APIModel


class MatchBreakdown(APIModel):
    required_skills_matched: list[str]
    required_skills_missing: list[str]
    preferred_skills_matched: list[str]
    preferred_skills_missing: list[str]
    experience_score: int | None
    candidate_experience_years: Decimal | None
    location_score: int | None
    candidate_location: str | None
    used_completed_resume_parse: bool


class JobCandidateMatchRead(APIModel):
    candidate_id: str
    candidate_name: str
    application_id: str
    application_status: ApplicationStatus
    score: int = Field(ge=0, le=100)
    score_method: str
    reasons: list[str]
    breakdown: MatchBreakdown
