import re
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.application import Application, ApplicationStatus
from app.models.candidate import Candidate, CandidateEducation, CandidateSkill
from app.models.job import Job, JobSkill, JobSkillKind, Skill
from app.models.resume import (
    Resume,
    ResumeParseAttempt,
    ResumeParseAttemptStatus,
    ResumeUploadStatus,
)
from app.models.user import User, UserRole
from app.schemas.common import PaginatedResponse
from app.schemas.matching import JobCandidateMatchRead, MatchBreakdown

_REQUIRED_SKILL_WEIGHT = 60
_PREFERRED_SKILL_WEIGHT = 10
_EXPERIENCE_WEIGHT = 20
_LOCATION_WEIGHT = 10
_SKILL_ALIASES = {
    "js": "javascript",
    "javascript": "javascript",
    "reactjs": "react",
    "react": "react",
    "postgres": "postgresql",
    "postgresql": "postgresql",
}


def _normalize_skill(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "", value.casefold())
    return _SKILL_ALIASES.get(normalized, normalized)


def _score_experience(
    candidate_years: Decimal | None,
    minimum: Decimal | None,
    maximum: Decimal | None,
) -> int:
    if candidate_years is None:
        return 0
    years = float(candidate_years)
    low = float(minimum) if minimum is not None else None
    high = float(maximum) if maximum is not None else None
    if low is not None and years < low:
        ratio = years / low if low > 0 else 1
    elif high is not None and years > high:
        ratio = high / years if years > 0 else 0
    else:
        ratio = 1
    return round(max(0, min(1, ratio)) * 100)


def _score_location(candidate_location: str | None, job_location: str) -> int:
    if "remote" in job_location.casefold():
        return 100
    if not candidate_location:
        return 0
    candidate_value = candidate_location.strip().casefold()
    job_value = job_location.strip().casefold()
    return 100 if candidate_value in job_value or job_value in candidate_value else 0


def _parsed_resume_skills(data: dict | None) -> set[str]:
    if not data:
        return set()
    groups = data.get("skills")
    if not isinstance(groups, dict):
        return set()
    return {
        _normalize_skill(skill)
        for values in groups.values()
        if isinstance(values, list)
        for skill in values
        if isinstance(skill, str) and skill.strip()
    }


def _latest_active_parse_data(
    db: Session,
    organization_id: str,
    candidate_ids: list[str],
) -> dict[str, dict | None]:
    if not candidate_ids:
        return {}
    rows = db.execute(
        select(
            Resume.candidate_id,
            ResumeParseAttempt.status,
            ResumeParseAttempt.extracted_data,
        )
        .join(
            ResumeParseAttempt,
            (ResumeParseAttempt.resume_id == Resume.id)
            & (ResumeParseAttempt.organization_id == Resume.organization_id),
        )
        .where(
            Resume.organization_id == organization_id,
            Resume.candidate_id.in_(candidate_ids),
            Resume.is_active.is_(True),
            Resume.deleted_at.is_(None),
            Resume.upload_status == ResumeUploadStatus.AVAILABLE,
        )
        .order_by(
            Resume.candidate_id,
            ResumeParseAttempt.attempt_number.desc(),
        )
    ).all()
    latest: dict[str, dict | None] = {}
    for candidate_id, attempt_status, extracted_data in rows:
        if candidate_id not in latest:
            latest[candidate_id] = (
                extracted_data
                if attempt_status == ResumeParseAttemptStatus.COMPLETED
                else None
            )
    return latest


def _job_skill_names(job: Job, kind: JobSkillKind) -> list[str]:
    return [
        link.skill.name
        for link in sorted(job.skills, key=lambda item: item.position)
        if link.kind == kind
    ]


def _candidate_skill_set(candidate: Candidate, parsed_data: dict | None) -> set[str]:
    skills = {
        _normalize_skill(link.skill.name)
        for link in candidate.skill_links
    }
    skills.update(
        _normalize_skill(technology)
        for experience in candidate.experiences
        for technology in experience.technologies
    )
    skills.update(_parsed_resume_skills(parsed_data))
    return skills


def _match_application(
    application: Application,
    required_skills: list[str],
    preferred_skills: list[str],
    job: Job,
    parsed_data: dict | None,
) -> JobCandidateMatchRead:
    candidate = application.candidate
    candidate_skills = _candidate_skill_set(candidate, parsed_data)

    required_matched = [
        skill for skill in required_skills
        if _normalize_skill(skill) in candidate_skills
    ]
    required_missing = [
        skill for skill in required_skills
        if _normalize_skill(skill) not in candidate_skills
    ]
    preferred_matched = [
        skill for skill in preferred_skills
        if _normalize_skill(skill) in candidate_skills
    ]
    preferred_missing = [
        skill for skill in preferred_skills
        if _normalize_skill(skill) not in candidate_skills
    ]

    weighted_points = 0.0
    available_weight = 0
    reasons: list[str] = []
    if required_skills:
        weight = _REQUIRED_SKILL_WEIGHT
        weighted_points += weight * len(required_matched) / len(required_skills)
        available_weight += weight
        if required_missing:
            reasons.append(f"Missing required skills: {', '.join(required_missing)}.")
        else:
            reasons.append("Matches all configured required skills.")
    if preferred_skills:
        weight = _PREFERRED_SKILL_WEIGHT
        weighted_points += weight * len(preferred_matched) / len(preferred_skills)
        available_weight += weight
        if preferred_missing:
            reasons.append(f"Missing preferred skills: {', '.join(preferred_missing)}.")
        else:
            reasons.append("Matches all configured preferred skills.")

    experience_score: int | None = None
    if job.experience_min is not None or job.experience_max is not None:
        experience_score = _score_experience(
            candidate.experience_years,
            job.experience_min,
            job.experience_max,
        )
        weighted_points += _EXPERIENCE_WEIGHT * experience_score / 100
        available_weight += _EXPERIENCE_WEIGHT
        if candidate.experience_years is None:
            reasons.append("Candidate experience is not listed.")
        else:
            reasons.append(
                f"Experience listed: {candidate.experience_years} years; "
                f"role range is {job.experience_min or 'unspecified'}–"
                f"{job.experience_max or 'unspecified'} years."
            )

    location_score: int | None = None
    if job.location:
        location_score = _score_location(candidate.location, job.location)
        weighted_points += _LOCATION_WEIGHT * location_score / 100
        available_weight += _LOCATION_WEIGHT
        if "remote" in job.location.casefold():
            reasons.append("The job is remote; candidate location is not a restriction.")
        elif location_score:
            reasons.append("Candidate location matches the job location.")
        elif candidate.location:
            reasons.append("Candidate location does not match the job location.")
        else:
            reasons.append("Candidate location is not listed.")

    score = round(weighted_points / available_weight * 100) if available_weight else 0
    if not required_skills and not preferred_skills and job.experience_min is None and job.experience_max is None:
        reasons.append("No skills or experience requirements are configured for this job.")
    reasons.append("This is an explainable heuristic, not a hiring recommendation.")

    return JobCandidateMatchRead(
        candidate_id=candidate.id,
        candidate_name=candidate.full_name,
        application_id=application.id,
        application_status=application.status,
        score=score,
        score_method="deterministic-v1",
        reasons=reasons,
        breakdown=MatchBreakdown(
            required_skills_matched=required_matched,
            required_skills_missing=required_missing,
            preferred_skills_matched=preferred_matched,
            preferred_skills_missing=preferred_missing,
            experience_score=experience_score,
            candidate_experience_years=candidate.experience_years,
            location_score=location_score,
            candidate_location=candidate.location,
            used_completed_resume_parse=parsed_data is not None,
        ),
    )


def rank_job_applications(
    db: Session,
    user: User,
    job_id: str,
    *,
    page: int,
    page_size: int,
    minimum_score: int | None,
    maximum_score: int | None,
    stage: ApplicationStatus | None,
    skill: str | None,
    location: str | None,
    min_experience: float | None,
    max_experience: float | None,
    max_notice_period_days: int | None,
    education: str | None,
) -> PaginatedResponse[JobCandidateMatchRead]:
    if user.role not in (UserRole.ADMIN, UserRole.RECRUITER) or user.organization_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")

    organization_id = user.organization_id
    job = db.scalar(
        select(Job)
        .where(Job.id == job_id, Job.organization_id == organization_id)
        .options(selectinload(Job.skills).joinedload(JobSkill.skill))
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    statement = (
        select(Application)
        .join(
            Candidate,
            and_(
                Candidate.id == Application.candidate_id,
                Candidate.organization_id == Application.organization_id,
            ),
        )
        .where(
            Application.organization_id == organization_id,
            Application.job_id == job_id,
            Application.status != ApplicationStatus.WITHDRAWN,
            Candidate.deleted_at.is_(None),
        )
        .options(
            selectinload(Application.candidate)
            .selectinload(Candidate.skill_links)
            .joinedload(CandidateSkill.skill),
            selectinload(Application.candidate).selectinload(Candidate.experiences),
        )
    )
    if stage is not None:
        statement = statement.where(Application.status == stage)
    if location:
        statement = statement.where(Candidate.location.ilike(f"%{location.strip()}%"))
    if min_experience is not None:
        statement = statement.where(Candidate.experience_years >= min_experience)
    if max_experience is not None:
        statement = statement.where(Candidate.experience_years <= max_experience)
    if max_notice_period_days is not None:
        statement = statement.where(Candidate.notice_period_days <= max_notice_period_days)
    if education:
        education_term = f"%{education.strip()}%"
        statement = statement.where(
            Candidate.educations.any(
                or_(
                    CandidateEducation.institution.ilike(education_term),
                    CandidateEducation.degree.ilike(education_term),
                    CandidateEducation.field_of_study.ilike(education_term),
                )
            )
        )

    applications = db.scalars(statement.order_by(Application.applied_at.desc())).unique().all()
    parsed_data_by_candidate = _latest_active_parse_data(
        db, organization_id, [application.candidate_id for application in applications]
    )
    required_skills = _job_skill_names(job, JobSkillKind.REQUIRED)
    preferred_skills = _job_skill_names(job, JobSkillKind.PREFERRED)
    application_matches = [
        (
            application,
            parsed_data_by_candidate.get(application.candidate_id),
            _match_application(
                application,
                required_skills,
                preferred_skills,
                job,
                parsed_data_by_candidate.get(application.candidate_id),
            ),
        )
        for application in applications
    ]
    if skill:
        requested = _normalize_skill(skill)
        application_matches = [
            item for item in application_matches
            if requested in _candidate_skill_set(item[0].candidate, item[1])
        ]
    matches = [item[2] for item in application_matches]
    if minimum_score is not None:
        matches = [match for match in matches if match.score >= minimum_score]
    if maximum_score is not None:
        matches = [match for match in matches if match.score <= maximum_score]
    matches.sort(key=lambda match: (-match.score, match.candidate_name.casefold(), match.candidate_id))
    total = len(matches)
    page_items = matches[(page - 1) * page_size : page * page_size]
    return PaginatedResponse.build(page_items, total, page, page_size)
