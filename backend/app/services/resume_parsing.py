import logging
import uuid
from datetime import datetime, timezone
from typing import cast

from fastapi import HTTPException, status
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload
from kombu.exceptions import OperationalError, VersionMismatch

from app.core.config import get_settings
from app.models.candidate import (
    Candidate,
    CandidateCertification,
    CandidateEducation,
    CandidateExperience,
    CandidateProject,
    CandidateSkill,
)
from app.models.job import Skill
from app.models.resume import (
    Resume,
    ResumeParseAttempt,
    ResumeParseAttemptStatus,
    ResumeProcessingStatus,
    ResumeUploadStatus,
)
from app.models.user import User
from app.schemas.candidate import (
    CandidateCertificationInput,
    CandidateEducationInput,
    CandidateExperienceInput,
    CandidateProjectInput,
)
from app.schemas.resume_parsing import (
    ResumeApprovalField,
    ResumeParseApprovalRead,
    ResumeParseAttemptRead,
    ResumeParseResultRead,
    ResumeParsingStatusRead,
    ResumeExtraction,
)
from app.services import resumes as resume_service
from app.services.skills import get_or_create_skill
from app.worker.tasks import process_resume_parse

logger = logging.getLogger(__name__)


class QueueUnavailable(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _attempt_query(resume: Resume):
    return select(ResumeParseAttempt).where(
        ResumeParseAttempt.organization_id == resume.organization_id,
        ResumeParseAttempt.resume_id == resume.id,
    )


def _latest_attempt(db: Session, resume: Resume) -> ResumeParseAttempt | None:
    return db.scalar(
        _attempt_query(resume)
        .order_by(ResumeParseAttempt.attempt_number.desc())
        .limit(1)
    )


def _attempt_read(attempt: ResumeParseAttempt) -> ResumeParseAttemptRead:
    return ResumeParseAttemptRead.model_validate(attempt)


def _parser_version() -> str:
    settings = get_settings()
    if settings.resume_parser_provider == "openai_compatible":
        return f"openai-compatible:{settings.resume_parser_model or 'unconfigured'}"[:100]
    return "deterministic-v1"


def _enqueue(attempt_id: str) -> None:
    try:
        process_resume_parse.delay(attempt_id)
    except (OperationalError, RedisError, OSError, VersionMismatch) as exc:
        raise QueueUnavailable from exc


def _resume_for_update(db: Session, user: User, resume_id: str) -> Resume:
    authorized = resume_service.get_resume_record(db, user, resume_id)
    resume = db.scalar(
        select(Resume)
        .where(
            Resume.id == authorized.id,
            Resume.organization_id == authorized.organization_id,
        )
        .with_for_update(of=Resume)
    )
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")
    return resume


def _queue_attempt(
    db: Session,
    user: User,
    resume_id: str,
    *,
    retry: bool,
) -> ResumeParseAttemptRead:
    resume = _resume_for_update(db, user, resume_id)
    if resume.upload_status != ResumeUploadStatus.AVAILABLE or resume.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only an available resume can be parsed",
        )
    latest = _latest_attempt(db, resume)
    active = latest is not None and latest.status in (
        ResumeParseAttemptStatus.QUEUED,
        ResumeParseAttemptStatus.PROCESSING,
    )
    if active:
        db.rollback()
        return _attempt_read(cast(ResumeParseAttempt, latest))
    if retry:
        if (
            resume.processing_status != ResumeProcessingStatus.FAILED
            or latest is None
            or latest.status != ResumeParseAttemptStatus.FAILED
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only a failed parsing attempt can be retried",
            )
    elif resume.processing_status != ResumeProcessingStatus.NOT_STARTED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Resume parsing is already complete or failed; use the retry endpoint after failure",
        )

    attempt_number = db.scalar(
        select(func.max(ResumeParseAttempt.attempt_number)).where(
            ResumeParseAttempt.organization_id == resume.organization_id,
            ResumeParseAttempt.resume_id == resume.id,
        )
    ) or 0
    attempt = ResumeParseAttempt(
        organization_id=resume.organization_id,
        resume_id=resume.id,
        requested_by_id=user.id,
        attempt_number=attempt_number + 1,
        status=ResumeParseAttemptStatus.QUEUED,
        parser_version=_parser_version(),
    )
    resume.processing_status = ResumeProcessingStatus.QUEUED
    db.add(attempt)
    db.commit()
    db.refresh(attempt)

    try:
        _enqueue(attempt.id)
    except QueueUnavailable as exc:
        attempt.status = ResumeParseAttemptStatus.FAILED
        attempt.completed_at = _now()
        attempt.error_code = "queue_unavailable"
        resume.processing_status = ResumeProcessingStatus.FAILED
        db.commit()
        logger.warning("Resume parsing queue unavailable attempt_id=%s", attempt.id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Resume parsing queue is temporarily unavailable",
        ) from exc
    return _attempt_read(attempt)


def queue_resume_parse(
    db: Session,
    user: User,
    resume_id: str,
) -> ResumeParseAttemptRead:
    return _queue_attempt(db, user, resume_id, retry=False)


def retry_resume_parse(
    db: Session,
    user: User,
    resume_id: str,
) -> ResumeParseAttemptRead:
    return _queue_attempt(db, user, resume_id, retry=True)


def get_resume_parse_status(
    db: Session,
    user: User,
    resume_id: str,
) -> ResumeParsingStatusRead:
    resume = resume_service.get_resume_record(db, user, resume_id)
    latest = _latest_attempt(db, resume)
    return ResumeParsingStatusRead(
        resume_id=resume.id,
        status=resume.processing_status,
        latest_attempt=_attempt_read(latest) if latest is not None else None,
    )


def get_resume_parse_result(
    db: Session,
    user: User,
    resume_id: str,
) -> ResumeParseResultRead:
    resume = resume_service.get_resume_record(db, user, resume_id)
    attempt = _latest_attempt(db, resume)
    if (
        attempt is None
        or attempt.status != ResumeParseAttemptStatus.COMPLETED
        or attempt.extracted_data is None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No completed resume parsing result is available",
        )
    return ResumeParseResultRead(
        **_attempt_read(attempt).model_dump(),
        extracted_data=ResumeExtraction.model_validate(attempt.extracted_data),
    )


def _clean_key(*values: str | None) -> tuple[str, ...]:
    return tuple((value or "").strip().casefold() for value in values)


def _append_approved_data(
    db: Session,
    candidate: Candidate,
    extraction: ResumeExtraction,
    fields: set[ResumeApprovalField],
) -> None:
    if ResumeApprovalField.SKILLS in fields:
        existing_names = {link.skill.name.casefold() for link in candidate.skill_links}
        position = max((link.position for link in candidate.skill_links), default=-1) + 1
        skill_groups = extraction.skills
        all_names = (
            skill_groups.technical_skills
            + skill_groups.programming_languages
            + skill_groups.frameworks
            + skill_groups.databases
            + skill_groups.cloud_devops_tools
        )
        for name in all_names:
            if name.casefold() in existing_names:
                continue
            candidate.skill_links.append(
                CandidateSkill(
                    organization_id=candidate.organization_id,
                    skill=get_or_create_skill(db, name),
                    position=position,
                )
            )
            existing_names.add(name.casefold())
            position += 1

    if ResumeApprovalField.EDUCATION in fields:
        existing = {
            _clean_key(
                item.institution,
                item.degree,
                item.field_of_study,
                str(item.start_date) if item.start_date else None,
                str(item.end_date) if item.end_date else None,
            )
            for item in candidate.educations
        }
        for parsed in extraction.education:
            if not parsed.institution:
                continue
            payload = CandidateEducationInput.model_validate(parsed.model_dump())
            key = _clean_key(
                payload.institution,
                payload.degree,
                payload.field_of_study,
                str(payload.start_date) if payload.start_date else None,
                str(payload.end_date) if payload.end_date else None,
            )
            if key not in existing:
                candidate.educations.append(
                    CandidateEducation(
                        organization_id=candidate.organization_id,
                        **payload.model_dump(),
                    )
                )
                existing.add(key)

    if ResumeApprovalField.EXPERIENCE in fields:
        existing = {
            _clean_key(
                item.company,
                item.title,
                str(item.start_date),
                str(item.end_date) if item.end_date else None,
            )
            for item in candidate.experiences
        }
        for parsed in extraction.experience:
            if not parsed.company or not parsed.title or parsed.start_date is None:
                continue
            payload = CandidateExperienceInput.model_validate(
                {
                    "company": parsed.company,
                    "title": parsed.title,
                    "start_date": parsed.start_date,
                    "end_date": parsed.end_date,
                    "is_current": parsed.is_current,
                    "description": "\n".join(parsed.responsibilities) or None,
                    "technologies": parsed.technologies,
                }
            )
            key = _clean_key(
                payload.company,
                payload.title,
                str(payload.start_date),
                str(payload.end_date) if payload.end_date else None,
            )
            if key not in existing:
                candidate.experiences.append(
                    CandidateExperience(
                        organization_id=candidate.organization_id,
                        **payload.model_dump(),
                    )
                )
                existing.add(key)

    if ResumeApprovalField.PROJECTS in fields:
        existing = {_clean_key(item.name, item.url) for item in candidate.projects}
        for parsed in extraction.projects:
            if not parsed.name:
                continue
            payload = CandidateProjectInput.model_validate(parsed.model_dump())
            key = _clean_key(payload.name, str(payload.url) if payload.url else None)
            if key not in existing:
                data = payload.model_dump()
                if data["url"] is not None:
                    data["url"] = str(data["url"])
                candidate.projects.append(
                    CandidateProject(organization_id=candidate.organization_id, **data)
                )
                existing.add(key)

    if ResumeApprovalField.CERTIFICATIONS in fields:
        existing = {
            _clean_key(item.name, item.issuer)
            for item in candidate.certifications
        }
        for parsed in extraction.certifications:
            payload = CandidateCertificationInput.model_validate(parsed.model_dump())
            key = _clean_key(payload.name, payload.issuer)
            if key not in existing:
                candidate.certifications.append(
                    CandidateCertification(
                        organization_id=candidate.organization_id,
                        normalized_name=payload.name.casefold(),
                        normalized_issuer=(payload.issuer or "").casefold(),
                        **payload.model_dump(),
                    )
                )
                existing.add(key)


def approve_resume_parse(
    db: Session,
    user: User,
    resume_id: str,
    fields: list[ResumeApprovalField],
) -> ResumeParseApprovalRead:
    resume = _resume_for_update(db, user, resume_id)
    attempt = _latest_attempt(db, resume)
    if (
        attempt is None
        or attempt.status != ResumeParseAttemptStatus.COMPLETED
        or attempt.extracted_data is None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only a completed parsing result can be approved",
        )
    candidate = db.scalar(
        select(Candidate)
        .where(
            Candidate.id == resume.candidate_id,
            Candidate.organization_id == resume.organization_id,
            Candidate.deleted_at.is_(None),
        )
        .options(
            selectinload(Candidate.skill_links).joinedload(CandidateSkill.skill),
            selectinload(Candidate.educations),
            selectinload(Candidate.experiences),
            selectinload(Candidate.projects),
            selectinload(Candidate.certifications),
        )
        .with_for_update(of=Candidate)
    )
    if candidate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found")

    extraction = ResumeExtraction.model_validate(attempt.extracted_data)
    selected = set(fields)
    personal_fields = {
        ResumeApprovalField.FULL_NAME: ("full_name", "full_name"),
        ResumeApprovalField.PHONE: ("phone", "phone"),
        ResumeApprovalField.LOCATION: ("location", "location"),
        ResumeApprovalField.LINKEDIN_URL: ("linkedin_url", "linkedin_url"),
        ResumeApprovalField.GITHUB_URL: ("github_url", "github_url"),
        ResumeApprovalField.PORTFOLIO_URL: ("portfolio_url", "portfolio_url"),
    }
    for selected_field, (source, target) in personal_fields.items():
        value = getattr(extraction.personal, source)
        if selected_field in selected and value is not None:
            setattr(candidate, target, str(value) if target.endswith("_url") else value)
    if ResumeApprovalField.EMAIL in selected and extraction.personal.email is not None:
        email = str(extraction.personal.email)
        if candidate.user_id is not None:
            linked_user = db.get(User, candidate.user_id)
            if linked_user is not None and email.casefold() != linked_user.email.casefold():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A linked candidate profile must keep the account email",
                )
        candidate.email = email
        candidate.normalized_email = email.casefold()

    _append_approved_data(db, candidate, extraction, selected)
    candidate.updated_at = _now()
    attempt.reviewed_by_id = user.id
    attempt.reviewed_at = candidate.updated_at
    prior_fields = set(attempt.accepted_fields or [])
    attempt.accepted_fields = sorted(prior_fields | {field.value for field in selected})
    db.commit()
    return ResumeParseApprovalRead(
        attempt_id=attempt.id,
        candidate_id=candidate.id,
        accepted_fields=fields,
        reviewed_at=attempt.reviewed_at,
    )
