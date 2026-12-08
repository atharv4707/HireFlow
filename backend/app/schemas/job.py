from datetime import datetime
from decimal import Decimal
from typing import Self

from pydantic import Field, field_validator, model_validator

from app.models.job import EmploymentType, JobStatus
from app.schemas.common import APIModel


def normalize_skills(value: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in value:
        name = raw.strip()
        if not name:
            continue
        key = name.casefold()
        if key not in seen:
            result.append(name)
            seen.add(key)
    return result


class JobCreate(APIModel):
    title: str = Field(min_length=2, max_length=255)
    description: str = Field(min_length=1, max_length=50_000)
    department: str | None = Field(default=None, max_length=100)
    location: str = Field(min_length=1, max_length=255)
    employment_type: EmploymentType
    experience_min: Decimal | None = Field(default=None, ge=0, le=80, decimal_places=1)
    experience_max: Decimal | None = Field(default=None, ge=0, le=80, decimal_places=1)
    salary_min: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    salary_max: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    salary_currency: str = Field(default="INR", min_length=3, max_length=3)
    required_skills: list[str] = Field(default_factory=list, max_length=100)
    preferred_skills: list[str] = Field(default_factory=list, max_length=100)
    status: JobStatus = JobStatus.DRAFT

    @field_validator("title", "location", "description")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field must not be blank")
        return value

    @field_validator("department")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("salary_currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        value = value.upper()
        if not value.isalpha():
            raise ValueError("Currency must be a three-letter code")
        return value

    @field_validator("required_skills", "preferred_skills")
    @classmethod
    def clean_skills(cls, value: list[str]) -> list[str]:
        cleaned = normalize_skills(value)
        if any(len(skill) > 100 for skill in cleaned):
            raise ValueError("Each skill must be 100 characters or fewer")
        return cleaned

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:
        non_nullable = {
            "title", "description", "location", "employment_type", "salary_currency",
            "status", "required_skills", "preferred_skills",
        }
        if any(name in self.model_fields_set and getattr(self, name) is None for name in non_nullable):
            raise ValueError("A non-nullable job field cannot be null")
        if self.experience_min is not None and self.experience_max is not None and self.experience_min > self.experience_max:
            raise ValueError("experience_min must not exceed experience_max")
        if self.salary_min is not None and self.salary_max is not None and self.salary_min > self.salary_max:
            raise ValueError("salary_min must not exceed salary_max")
        required = {skill.casefold() for skill in self.required_skills}
        preferred = {skill.casefold() for skill in self.preferred_skills}
        if required & preferred:
            raise ValueError("A skill cannot be both required and preferred")
        return self


class JobUpdate(APIModel):
    title: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = Field(default=None, min_length=1, max_length=50_000)
    department: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, min_length=1, max_length=255)
    employment_type: EmploymentType | None = None
    experience_min: Decimal | None = Field(default=None, ge=0, le=80, decimal_places=1)
    experience_max: Decimal | None = Field(default=None, ge=0, le=80, decimal_places=1)
    salary_min: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    salary_max: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    salary_currency: str | None = Field(default=None, min_length=3, max_length=3)
    required_skills: list[str] | None = Field(default=None, max_length=100)
    preferred_skills: list[str] | None = Field(default=None, max_length=100)
    status: JobStatus | None = None

    @field_validator("title", "location", "description")
    @classmethod
    def strip_optional_required_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("This field must not be blank")
        return value

    @field_validator("salary_currency")
    @classmethod
    def normalize_optional_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.upper()
        if not value.isalpha():
            raise ValueError("Currency must be a three-letter code")
        return value

    @field_validator("required_skills", "preferred_skills")
    @classmethod
    def clean_optional_skills(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = normalize_skills(value)
        if any(len(skill) > 100 for skill in cleaned):
            raise ValueError("Each skill must be 100 characters or fewer")
        return cleaned

    @field_validator("department")
    @classmethod
    def clean_department(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:
        non_nullable = {
            "title", "description", "location", "employment_type", "salary_currency",
            "status", "required_skills", "preferred_skills",
        }
        if any(name in self.model_fields_set and getattr(self, name) is None for name in non_nullable):
            raise ValueError("A non-nullable job field cannot be null")
        if self.experience_min is not None and self.experience_max is not None and self.experience_min > self.experience_max:
            raise ValueError("experience_min must not exceed experience_max")
        if self.salary_min is not None and self.salary_max is not None and self.salary_min > self.salary_max:
            raise ValueError("salary_min must not exceed salary_max")
        if self.required_skills is not None and self.preferred_skills is not None:
            required = {skill.casefold() for skill in self.required_skills}
            preferred = {skill.casefold() for skill in self.preferred_skills}
            if required & preferred:
                raise ValueError("A skill cannot be both required and preferred")
        return self


class JobListItem(APIModel):
    id: str
    title: str
    department: str | None
    location: str
    employment_type: EmploymentType
    experience_min: Decimal | None
    experience_max: Decimal | None
    salary_min: Decimal | None
    salary_max: Decimal | None
    salary_currency: str
    status: JobStatus
    applicants_count: int
    created_at: datetime
    updated_at: datetime


class JobDetail(JobListItem):
    description: str
    required_skills: list[str]
    preferred_skills: list[str]
