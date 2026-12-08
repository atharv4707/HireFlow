from datetime import datetime, timezone
from fastapi import HTTPException, status
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.application import Application, ApplicationStatus
from app.models.job import Job, JobSkill, JobSkillKind, JobStatus, Skill
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.job import JobCreate, JobDetail, JobListItem, JobUpdate
from app.services.skills import get_or_create_skill
from app.services.organizations import get_public_organization


def _organization_id(user: User) -> str:
    if user.organization_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An organization must be assigned before managing jobs",
        )
    return user.organization_id


def _skill_link(db: Session, job: Job, name: str, kind: JobSkillKind, position: int) -> None:
    job.skills.append(JobSkill(skill=get_or_create_skill(db, name), kind=kind, position=position))


def _replace_skills(db: Session, job: Job, required: list[str], preferred: list[str]) -> None:
    job.skills.clear()
    db.flush()
    for position, name in enumerate(required):
        _skill_link(db, job, name, JobSkillKind.REQUIRED, position)
    for position, name in enumerate(preferred):
        _skill_link(db, job, name, JobSkillKind.PREFERRED, position)


def _applicant_count(db: Session, job_id: str) -> int:
    return db.scalar(
        select(func.count(Application.id)).where(
            Application.job_id == job_id,
            Application.status != ApplicationStatus.WITHDRAWN,
        )
    ) or 0


def _applicant_counts(db: Session, job_ids: list[str]) -> dict[str, int]:
    if not job_ids:
        return {}
    rows = db.execute(
        select(Application.job_id, func.count(Application.id))
        .where(
            Application.job_id.in_(job_ids),
            Application.status != ApplicationStatus.WITHDRAWN,
        )
        .group_by(Application.job_id)
    ).all()
    return {job_id: count for job_id, count in rows}


def _job_detail(db: Session, job: Job) -> JobDetail:
    links = db.scalars(
        select(JobSkill)
        .options(joinedload(JobSkill.skill))
        .where(JobSkill.job_id == job.id)
        .order_by(JobSkill.kind, JobSkill.position)
    ).all()
    required = [link.skill.name for link in links if link.kind == JobSkillKind.REQUIRED]
    preferred = [link.skill.name for link in links if link.kind == JobSkillKind.PREFERRED]
    return JobDetail(
        id=job.id,
        title=job.title,
        description=job.description,
        department=job.department,
        location=job.location,
        employment_type=job.employment_type,
        experience_min=job.experience_min,
        experience_max=job.experience_max,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        status=job.status,
        applicants_count=_applicant_count(db, job.id),
        required_skills=required,
        preferred_skills=preferred,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _job_list_item(job: Job, applicants_count: int) -> JobListItem:
    return JobListItem(
        id=job.id,
        title=job.title,
        department=job.department,
        location=job.location,
        employment_type=job.employment_type,
        experience_min=job.experience_min,
        experience_max=job.experience_max,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        status=job.status,
        applicants_count=applicants_count,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _build_job_query(
    statement: Select,
    *,
    search: str | None,
    location: str | None,
    employment_type: str | None,
    job_status: JobStatus | None,
) -> Select:
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(or_(Job.title.ilike(term), Job.description.ilike(term), Job.department.ilike(term)))
    if location:
        statement = statement.where(Job.location.ilike(f"%{location.strip()}%"))
    if employment_type is not None:
        statement = statement.where(Job.employment_type == employment_type)
    if job_status is not None:
        statement = statement.where(Job.status == job_status)
    return statement


def list_jobs(
    db: Session,
    user: User,
    *,
    page: int,
    page_size: int,
    search: str | None,
    job_status: JobStatus | None,
    location: str | None,
    employment_type: str | None,
) -> PaginatedResponse[JobListItem]:
    organization_id = _organization_id(user)
    base = _build_job_query(
        select(Job).where(Job.organization_id == organization_id),
        search=search,
        location=location,
        employment_type=employment_type,
        job_status=job_status,
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    records = db.scalars(
        base.options(selectinload(Job.skills).joinedload(JobSkill.skill))
        .order_by(Job.created_at.desc(), Job.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    applicant_counts = _applicant_counts(db, [job.id for job in records])
    return PaginatedResponse.build(
        [_job_list_item(job, applicant_counts.get(job.id, 0)) for job in records],
        total,
        page,
        page_size,
    )


def list_public_jobs(
    db: Session,
    *,
    page: int,
    page_size: int,
    search: str | None,
    location: str | None,
    employment_type: str | None,
    organization_id: str | None = None,
) -> PaginatedResponse[JobListItem]:
    filters = [Job.status == JobStatus.OPEN]
    if organization_id is not None:
        filters.append(Job.organization_id == organization_id)
    base = _build_job_query(
        select(Job).where(*filters),
        search=search,
        location=location,
        employment_type=employment_type,
        job_status=None,
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    records = db.scalars(
        base.order_by(Job.created_at.desc(), Job.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    applicant_counts = _applicant_counts(db, [job.id for job in records])
    return PaginatedResponse.build(
        [_job_list_item(job, applicant_counts.get(job.id, 0)) for job in records],
        total,
        page,
        page_size,
    )


def get_public_organization_id(db: Session, public_slug: str) -> str:
    return get_public_organization(db, public_slug).id


def get_public_job_for_organization(db: Session, public_slug: str, job_id: str) -> JobDetail:
    organization = get_public_organization(db, public_slug)
    job = db.scalar(
        select(Job)
        .where(
            Job.id == job_id,
            Job.organization_id == organization.id,
            Job.status == JobStatus.OPEN,
        )
        .options(selectinload(Job.skills).joinedload(JobSkill.skill))
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return _job_detail(db, job)


def get_job(db: Session, user: User, job_id: str) -> JobDetail:
    job = db.scalar(
        select(Job)
        .where(Job.id == job_id, Job.organization_id == _organization_id(user))
        .options(selectinload(Job.skills).joinedload(JobSkill.skill))
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return _job_detail(db, job)


def get_public_job(db: Session, job_id: str) -> JobDetail:
    job = db.scalar(
        select(Job)
        .where(Job.id == job_id, Job.status == JobStatus.OPEN)
        .options(selectinload(Job.skills).joinedload(JobSkill.skill))
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return _job_detail(db, job)


def create_job(db: Session, user: User, payload: JobCreate) -> JobDetail:
    job = Job(
        organization_id=_organization_id(user),
        created_by_id=user.id,
        title=payload.title,
        description=payload.description,
        department=payload.department,
        location=payload.location,
        employment_type=payload.employment_type,
        experience_min=payload.experience_min,
        experience_max=payload.experience_max,
        salary_min=payload.salary_min,
        salary_max=payload.salary_max,
        salary_currency=payload.salary_currency,
        status=payload.status,
    )
    db.add(job)
    db.flush()
    _replace_skills(db, job, payload.required_skills, payload.preferred_skills)
    db.commit()
    db.refresh(job)
    return _job_detail(db, job)


def update_job(db: Session, user: User, job_id: str, payload: JobUpdate) -> JobDetail:
    job = db.scalar(
        select(Job).where(Job.id == job_id, Job.organization_id == _organization_id(user))
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    updates = payload.model_dump(exclude_unset=True)
    non_nullable = {
        "title", "description", "location", "employment_type", "salary_currency",
        "status", "required_skills", "preferred_skills",
    }
    if any(key in updates and updates[key] is None for key in non_nullable):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A non-nullable job field cannot be null")

    next_experience_min = updates.get("experience_min", job.experience_min)
    next_experience_max = updates.get("experience_max", job.experience_max)
    next_salary_min = updates.get("salary_min", job.salary_min)
    next_salary_max = updates.get("salary_max", job.salary_max)
    if next_experience_min is not None and next_experience_max is not None and next_experience_min > next_experience_max:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="experience_min must not exceed experience_max")
    if next_salary_min is not None and next_salary_max is not None and next_salary_min > next_salary_max:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="salary_min must not exceed salary_max")

    required = updates.pop("required_skills", None)
    preferred = updates.pop("preferred_skills", None)
    for key, value in updates.items():
        setattr(job, key, value)
    if "status" in updates:
        job.closed_at = datetime.now(timezone.utc) if job.status == JobStatus.CLOSED else None
    if required is not None or preferred is not None:
        current_required, current_preferred = _skills_by_kind(db, job.id)
        next_required = required if required is not None else current_required
        next_preferred = preferred if preferred is not None else current_preferred
        if {s.casefold() for s in next_required} & {s.casefold() for s in next_preferred}:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A skill cannot be both required and preferred")
        _replace_skills(db, job, next_required, next_preferred)
    db.commit()
    db.refresh(job)
    return _job_detail(db, job)


def close_job(db: Session, user: User, job_id: str) -> JobDetail:
    job = db.scalar(
        select(Job).where(Job.id == job_id, Job.organization_id == _organization_id(user))
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    job.status = JobStatus.CLOSED
    job.closed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    return _job_detail(db, job)


def _skills_by_kind(db: Session, job_id: str) -> tuple[list[str], list[str]]:
    links = db.scalars(
        select(JobSkill)
        .options(joinedload(JobSkill.skill))
        .where(JobSkill.job_id == job_id)
        .order_by(JobSkill.kind, JobSkill.position)
    ).all()
    required = [link.skill.name for link in links if link.kind == JobSkillKind.REQUIRED]
    preferred = [link.skill.name for link in links if link.kind == JobSkillKind.PREFERRED]
    return required, preferred
