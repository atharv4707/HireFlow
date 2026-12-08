from datetime import date, datetime
from enum import Enum
from typing import Self

from pydantic import AnyHttpUrl, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.resume import ResumeParseAttemptStatus, ResumeProcessingStatus
from app.schemas.common import APIModel


class ExtractionModel(APIModel):
    model_config = ConfigDict(extra="forbid")


class ParsedPersonalInfo(ExtractionModel):
    full_name: str | None = Field(default=None, max_length=255)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    location: str | None = Field(default=None, max_length=255)
    linkedin_url: AnyHttpUrl | None = None
    github_url: AnyHttpUrl | None = None
    portfolio_url: AnyHttpUrl | None = None

    @field_validator("full_name", "phone", "location")
    @classmethod
    def clean_text(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class ParsedSkillGroups(ExtractionModel):
    technical_skills: list[str] = Field(default_factory=list, max_length=100)
    programming_languages: list[str] = Field(default_factory=list, max_length=100)
    frameworks: list[str] = Field(default_factory=list, max_length=100)
    databases: list[str] = Field(default_factory=list, max_length=100)
    cloud_devops_tools: list[str] = Field(default_factory=list, max_length=100)

    @field_validator(
        "technical_skills",
        "programming_languages",
        "frameworks",
        "databases",
        "cloud_devops_tools",
    )
    @classmethod
    def clean_skills(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for value in values:
            name = value.strip()
            if name and name.casefold() not in seen:
                if len(name) > 100:
                    raise ValueError("Skill names must be 100 characters or fewer")
                cleaned.append(name)
                seen.add(name.casefold())
        return cleaned


class ParsedEducation(ExtractionModel):
    institution: str | None = Field(default=None, max_length=255)
    degree: str | None = Field(default=None, max_length=150)
    field_of_study: str | None = Field(default=None, max_length=150)
    start_date: date | None = None
    end_date: date | None = None
    grade: str | None = Field(default=None, max_length=100)

    @field_validator("institution", "degree", "field_of_study", "grade")
    @classmethod
    def clean_text(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must not be later than end_date")
        return self


class ParsedExperience(ExtractionModel):
    company: str | None = Field(default=None, max_length=255)
    title: str | None = Field(default=None, max_length=255)
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool = False
    responsibilities: list[str] = Field(default_factory=list, max_length=50)
    technologies: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("company", "title")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("responsibilities", "technologies")
    @classmethod
    def clean_lists(cls, values: list[str]) -> list[str]:
        return [value.strip() for value in values if value.strip()]

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must not be later than end_date")
        if self.is_current and self.end_date is not None:
            raise ValueError("Current experience must not have an end_date")
        return self


class ParsedProject(ExtractionModel):
    name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=10_000)
    technologies: list[str] = Field(default_factory=list, max_length=50)
    url: AnyHttpUrl | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("technologies")
    @classmethod
    def clean_technologies(cls, values: list[str]) -> list[str]:
        return [value.strip() for value in values if value.strip()]


class ParsedCertification(ExtractionModel):
    name: str = Field(min_length=1, max_length=255)
    issuer: str | None = Field(default=None, max_length=255)
    issued_date: date | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Certification name must not be blank")
        return value

    @field_validator("issuer")
    @classmethod
    def clean_issuer(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class ResumeExtraction(ExtractionModel):
    personal: ParsedPersonalInfo = Field(default_factory=ParsedPersonalInfo)
    skills: ParsedSkillGroups = Field(default_factory=ParsedSkillGroups)
    education: list[ParsedEducation] = Field(default_factory=list, max_length=50)
    experience: list[ParsedExperience] = Field(default_factory=list, max_length=100)
    projects: list[ParsedProject] = Field(default_factory=list, max_length=100)
    certifications: list[ParsedCertification] = Field(default_factory=list, max_length=100)
    warnings: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("warnings")
    @classmethod
    def validate_warnings(cls, values: list[str]) -> list[str]:
        allowed = {
            "no_text_extracted",
            "llm_fallback:provider_not_configured",
            "llm_fallback:provider_unavailable",
            "llm_fallback:invalid_provider_response",
        }
        if any(value not in allowed for value in values):
            raise ValueError("Warnings must use recognized codes")
        return values


class ResumeApprovalField(str, Enum):
    FULL_NAME = "full_name"
    EMAIL = "email"
    PHONE = "phone"
    LOCATION = "location"
    LINKEDIN_URL = "linkedin_url"
    GITHUB_URL = "github_url"
    PORTFOLIO_URL = "portfolio_url"
    SKILLS = "skills"
    EDUCATION = "education"
    EXPERIENCE = "experience"
    PROJECTS = "projects"
    CERTIFICATIONS = "certifications"


class ResumeParseAttemptRead(APIModel):
    id: str
    resume_id: str
    attempt_number: int
    status: ResumeParseAttemptStatus
    parser_version: str
    queued_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    error_code: str | None


class ResumeParsingStatusRead(APIModel):
    resume_id: str
    status: ResumeProcessingStatus
    latest_attempt: ResumeParseAttemptRead | None


class ResumeParseResultRead(ResumeParseAttemptRead):
    extracted_data: ResumeExtraction


class ResumeParseApprovalRequest(APIModel):
    fields: list[ResumeApprovalField] = Field(min_length=1, max_length=12)

    @field_validator("fields")
    @classmethod
    def unique_fields(cls, values: list[ResumeApprovalField]) -> list[ResumeApprovalField]:
        if len(set(values)) != len(values):
            raise ValueError("Approval fields must be unique")
        return values


class ResumeParseApprovalRead(APIModel):
    attempt_id: str
    candidate_id: str
    accepted_fields: list[ResumeApprovalField]
    reviewed_at: datetime
