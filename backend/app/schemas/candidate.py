from datetime import date, datetime
from decimal import Decimal
from typing import Self

from pydantic import AnyHttpUrl, EmailStr, Field, field_validator, model_validator

from app.schemas.common import APIModel


def _clean_text(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("This field must not be blank")
    return value


def _dedupe_names(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        name = _clean_text(raw)
        key = name.casefold()
        if key not in seen:
            result.append(name)
            seen.add(key)
    if any(len(name) > 100 for name in result):
        raise ValueError("Skill names must be 100 characters or fewer")
    return result


class CandidateSkillInput(APIModel):
    name: str = Field(min_length=1, max_length=100)
    proficiency: str | None = Field(default=None, max_length=32)
    years_experience: Decimal | None = Field(default=None, ge=0, le=80, decimal_places=1)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return _clean_text(value)

    @field_validator("proficiency")
    @classmethod
    def clean_proficiency(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class CandidateEducationInput(APIModel):
    institution: str = Field(min_length=1, max_length=255)
    degree: str | None = Field(default=None, max_length=150)
    field_of_study: str | None = Field(default=None, max_length=150)
    grade: str | None = Field(default=None, max_length=100)
    start_date: date | None = None
    end_date: date | None = None
    description: str | None = Field(default=None, max_length=10_000)

    @field_validator("institution")
    @classmethod
    def clean_institution(cls, value: str) -> str:
        return _clean_text(value)

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must not be later than end_date")
        return self


class CandidateExperienceInput(APIModel):
    title: str = Field(min_length=1, max_length=255)
    company: str = Field(min_length=1, max_length=255)
    location: str | None = Field(default=None, max_length=255)
    employment_type: str | None = Field(default=None, max_length=50)
    start_date: date
    end_date: date | None = None
    is_current: bool = False
    description: str | None = Field(default=None, max_length=10_000)
    technologies: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("title", "company")
    @classmethod
    def clean_required_text(cls, value: str) -> str:
        return _clean_text(value)

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        if self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must not be later than end_date")
        if self.is_current and self.end_date is not None:
            raise ValueError("Current experience must not have an end_date")
        if self.is_current and self.start_date > date.today():
            raise ValueError("Current experience cannot start in the future")
        return self

    @field_validator("technologies")
    @classmethod
    def unique_technologies(cls, value: list[str]) -> list[str]:
        return _dedupe_names(value)


class CandidateProjectInput(APIModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=10_000)
    url: AnyHttpUrl | None = None
    technologies: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return _clean_text(value)

    @field_validator("technologies")
    @classmethod
    def clean_technologies(cls, value: list[str]) -> list[str]:
        return _dedupe_names(value)


class CandidateCertificationInput(APIModel):
    name: str = Field(min_length=1, max_length=255)
    issuer: str | None = Field(default=None, max_length=255)
    issued_date: date | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return _clean_text(value)

    @field_validator("issuer")
    @classmethod
    def clean_issuer(cls, value: str | None) -> str | None:
        return _clean_text(value) if value is not None else None


class CandidateProfileFields(APIModel):
    phone: str | None = Field(default=None, max_length=32)
    location: str | None = Field(default=None, max_length=255)
    professional_summary: str | None = Field(default=None, max_length=10_000)
    portfolio_url: AnyHttpUrl | None = None
    linkedin_url: AnyHttpUrl | None = None
    github_url: AnyHttpUrl | None = None
    notice_period_days: int | None = Field(default=None, ge=0, le=365)
    experience_years: Decimal | None = Field(default=None, ge=0, le=80, decimal_places=1)
    skills: list[CandidateSkillInput] = Field(default_factory=list, max_length=100)
    education: list[CandidateEducationInput] = Field(default_factory=list, max_length=50)
    experience: list[CandidateExperienceInput] = Field(default_factory=list, max_length=100)
    projects: list[CandidateProjectInput] = Field(default_factory=list, max_length=100)
    certifications: list[CandidateCertificationInput] = Field(default_factory=list, max_length=100)

    @field_validator("phone", "location")
    @classmethod
    def clean_optional_strings(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("skills")
    @classmethod
    def unique_skills(cls, value: list[CandidateSkillInput]) -> list[CandidateSkillInput]:
        names = [item.name for item in value]
        if len({name.casefold() for name in names}) != len(names):
            raise ValueError("Candidate skills must be unique")
        return value


class CandidateCreate(CandidateProfileFields):
    name: str = Field(min_length=2, max_length=255)
    email: EmailStr

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return _clean_text(value)


class CandidateUpdate(APIModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    location: str | None = Field(default=None, max_length=255)
    professional_summary: str | None = Field(default=None, max_length=10_000)
    portfolio_url: AnyHttpUrl | None = None
    linkedin_url: AnyHttpUrl | None = None
    github_url: AnyHttpUrl | None = None
    notice_period_days: int | None = Field(default=None, ge=0, le=365)
    experience_years: Decimal | None = Field(default=None, ge=0, le=80, decimal_places=1)
    skills: list[CandidateSkillInput] | None = Field(default=None, max_length=100)
    education: list[CandidateEducationInput] | None = Field(default=None, max_length=50)
    experience: list[CandidateExperienceInput] | None = Field(default=None, max_length=100)
    projects: list[CandidateProjectInput] | None = Field(default=None, max_length=100)
    certifications: list[CandidateCertificationInput] | None = Field(default=None, max_length=100)

    @field_validator("name")
    @classmethod
    def clean_optional_name(cls, value: str | None) -> str | None:
        return _clean_text(value) if value is not None else None

    @field_validator("phone", "location")
    @classmethod
    def clean_optional_strings(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("skills")
    @classmethod
    def unique_optional_skills(cls, value: list[CandidateSkillInput] | None) -> list[CandidateSkillInput] | None:
        if value is None:
            return None
        names = [item.name for item in value]
        if len({name.casefold() for name in names}) != len(names):
            raise ValueError("Candidate skills must be unique")
        return value

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> Self:
        for field in ("name", "email", "skills", "education", "experience", "projects", "certifications"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class CandidateSkillRead(APIModel):
    name: str
    proficiency: str | None
    years_experience: Decimal | None


class CandidateEducationRead(CandidateEducationInput):
    id: str


class CandidateExperienceRead(CandidateExperienceInput):
    id: str


class CandidateProjectRead(CandidateProjectInput):
    id: str


class CandidateCertificationRead(CandidateCertificationInput):
    id: str


class CandidateTagRead(APIModel):
    id: str
    name: str
    created_at: datetime


class CandidateListItem(APIModel):
    id: str
    name: str
    initials: str
    role: str | None = None
    job_id: str | None = Field(default=None, serialization_alias="jobId")
    location: str | None
    experience: str | None
    experience_years: Decimal | None
    stage: str | None = None
    score: int | None = None
    email: EmailStr
    phone: str | None
    skills: list[str]
    missing: list[str] | None = None
    education: str | None
    source: str | None = None
    created_at: datetime
    updated_at: datetime


class CandidateDetail(CandidateListItem):
    professional_summary: str | None
    portfolio_url: str | None
    linkedin_url: str | None
    github_url: str | None
    notice_period_days: int | None
    education_records: list[CandidateEducationRead]
    experience_records: list[CandidateExperienceRead]
    projects: list[CandidateProjectRead]
    certifications: list[CandidateCertificationRead]
    tags: list[CandidateTagRead]


class CandidateNoteCreate(APIModel):
    content: str = Field(min_length=1, max_length=10_000)

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str) -> str:
        return _clean_text(value)


class CandidateNoteUpdate(APIModel):
    content: str = Field(min_length=1, max_length=10_000)

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str) -> str:
        return _clean_text(value)


class CandidateNoteRead(APIModel):
    id: str
    candidate_id: str
    author_user_id: str
    content: str
    created_at: datetime
    updated_at: datetime


class CandidateTagCreate(APIModel):
    name: str = Field(min_length=1, max_length=50)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return _clean_text(value)


class CandidateAccountLinkRequest(APIModel):
    email: EmailStr
