from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.candidate import (
    Candidate,
    CandidateCertification,
    CandidateEducation,
    CandidateExperience,
    CandidateNote,
    CandidateProject,
    CandidateSkill,
    CandidateTag,
)
from app.models.job import Skill
from app.models.organization import Organization
from app.models.user import User, UserRole, UserStatus
from app.schemas.candidate import (
    CandidateCreate,
    CandidateCertificationRead,
    CandidateCertificationInput,
    CandidateDetail,
    CandidateEducationInput,
    CandidateEducationRead,
    CandidateExperienceInput,
    CandidateExperienceRead,
    CandidateListItem,
    CandidateNoteCreate,
    CandidateNoteRead,
    CandidateNoteUpdate,
    CandidateProjectInput,
    CandidateProjectRead,
    CandidateSkillInput,
    CandidateTagCreate,
    CandidateTagRead,
    CandidateUpdate,
)
from app.schemas.common import PaginatedResponse
from app.services.skills import get_or_create_skill

CandidateSort = Literal["created_at", "updated_at", "name", "email", "location", "experience_years"]


def _organization_id(user: User) -> str:
    if user.organization_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An organization must be assigned before managing candidates",
        )
    return user.organization_id


def _require_candidate_manager(user: User) -> str:
    if user.role not in (UserRole.ADMIN, UserRole.RECRUITER):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    return _organization_id(user)


def _base_candidate_query(user: User) -> Select:
    if user.role == UserRole.CANDIDATE:
        return select(Candidate).where(
            Candidate.user_id == user.id,
            Candidate.deleted_at.is_(None),
        )
    if user.role not in (UserRole.ADMIN, UserRole.RECRUITER):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    organization_id = _organization_id(user)
    return select(Candidate).where(
        Candidate.organization_id == organization_id,
        Candidate.deleted_at.is_(None),
    )


def _candidate_options():
    return (
        selectinload(Candidate.skill_links).joinedload(CandidateSkill.skill),
        selectinload(Candidate.educations),
        selectinload(Candidate.experiences),
        selectinload(Candidate.projects),
        selectinload(Candidate.certifications),
        selectinload(Candidate.tags),
    )


def _load_candidate(db: Session, user: User, candidate_id: str) -> Candidate:
    candidate = db.scalar(
        _base_candidate_query(user)
        .where(Candidate.id == candidate_id)
        .options(*_candidate_options())
    )
    if candidate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found")
    return candidate


def _skill_names(candidate: Candidate) -> list[str]:
    return [
        link.skill.name
        for link in sorted(candidate.skill_links, key=lambda link: link.position)
    ]


def _education_summary(candidate: Candidate) -> str | None:
    if not candidate.educations:
        return None
    education = sorted(candidate.educations, key=lambda item: item.end_date or item.start_date or datetime.min.date(), reverse=True)[0]
    return ", ".join(part for part in (education.degree, education.field_of_study, education.institution) if part)


def _experience_label(candidate: Candidate) -> str | None:
    if candidate.experience_years is None:
        return None
    return f"{candidate.experience_years.normalize()} yrs"


def _estimate_experience_years(experiences: list[CandidateExperienceInput]) -> Decimal | None:
    intervals: list[tuple[date, date]] = []
    today = date.today()
    for experience in experiences:
        end = experience.end_date or (today if experience.is_current else None)
        if end is not None:
            intervals.append((experience.start_date, end))
    if not intervals:
        return None

    intervals.sort()
    total_days = 0
    active_start, active_end = intervals[0]
    for start, end in intervals[1:]:
        if start <= active_end:
            active_end = max(active_end, end)
        else:
            total_days += (active_end - active_start).days
            active_start, active_end = start, end
    total_days += (active_end - active_start).days
    years = Decimal(total_days) / Decimal("365.25")
    return years.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _list_item(candidate: Candidate) -> CandidateListItem:
    initials = "".join(part[0] for part in candidate.full_name.split() if part).upper()
    return CandidateListItem(
        id=candidate.id,
        name=candidate.full_name,
        initials=initials,
        role=None,
        job_id=None,
        location=candidate.location,
        experience=_experience_label(candidate),
        experience_years=candidate.experience_years,
        stage=None,
        score=None,
        email=candidate.email,
        phone=candidate.phone,
        skills=_skill_names(candidate),
        missing=None,
        education=_education_summary(candidate),
        source=None,
        created_at=candidate.created_at,
        updated_at=candidate.updated_at,
    )


def _detail(candidate: Candidate) -> CandidateDetail:
    return CandidateDetail(
        **_list_item(candidate).model_dump(),
        professional_summary=candidate.professional_summary,
        portfolio_url=candidate.portfolio_url,
        linkedin_url=candidate.linkedin_url,
        github_url=candidate.github_url,
        notice_period_days=candidate.notice_period_days,
        education_records=[
            CandidateEducationRead.model_validate(item)
            for item in sorted(candidate.educations, key=lambda row: row.start_date or datetime.min.date(), reverse=True)
        ],
        experience_records=[
            CandidateExperienceRead.model_validate(item)
            for item in sorted(candidate.experiences, key=lambda row: row.start_date, reverse=True)
        ],
        projects=[CandidateProjectRead.model_validate(item) for item in candidate.projects],
        certifications=[
            CandidateCertificationRead.model_validate(item)
            for item in candidate.certifications
        ],
        tags=[CandidateTagRead.model_validate(item) for item in candidate.tags],
    )


def _replace_skills(db: Session, candidate: Candidate, skills: list[CandidateSkillInput]) -> None:
    candidate.skill_links.clear()
    db.flush()
    for position, raw_item in enumerate(skills):
        item = CandidateSkillInput.model_validate(raw_item)
        candidate.skill_links.append(
            CandidateSkill(
                organization_id=candidate.organization_id,
                skill=get_or_create_skill(db, item.name),
                proficiency=item.proficiency,
                years_experience=item.years_experience,
                position=position,
            )
        )


def _replace_children(candidate: Candidate, field: str, values: list, model: type) -> None:
    children = getattr(candidate, field)
    children.clear()
    schema = {
        CandidateEducation: CandidateEducationInput,
        CandidateExperience: CandidateExperienceInput,
        CandidateProject: CandidateProjectInput,
        CandidateCertification: CandidateCertificationInput,
    }[model]
    for raw_payload in values:
        payload = schema.model_validate(raw_payload)
        data = payload.model_dump()
        if data.get("url") is not None:
            data["url"] = str(data["url"])
        children.append(
            model(
                organization_id=candidate.organization_id,
                **(
                    {
                        "normalized_name": data["name"].casefold(),
                        "normalized_issuer": (data.get("issuer") or "").casefold(),
                    }
                    if model is CandidateCertification
                    else {}
                ),
                **data,
            )
        )


def _create_profile_children(db: Session, candidate: Candidate, payload: CandidateCreate) -> None:
    _replace_skills(db, candidate, payload.skills)
    _replace_children(candidate, "educations", payload.education, CandidateEducation)
    _replace_children(candidate, "experiences", payload.experience, CandidateExperience)
    _replace_children(candidate, "projects", payload.projects, CandidateProject)
    _replace_children(
        candidate, "certifications", payload.certifications, CandidateCertification
    )


def _insert_candidate(
    db: Session,
    actor: User,
    organization_id: str,
    payload: CandidateCreate,
    linked_user: User | None,
) -> Candidate:
    linked_at = datetime.now(timezone.utc) if linked_user is not None else None
    candidate = Candidate(
        organization_id=organization_id,
        user_id=linked_user.id if linked_user is not None else None,
        created_by_id=actor.id,
        account_linked_at=linked_at,
        account_linked_by_id=actor.id if linked_user is not None else None,
        full_name=payload.name,
        email=str(payload.email),
        normalized_email=str(payload.email).casefold(),
        phone=payload.phone,
        location=payload.location,
        professional_summary=payload.professional_summary,
        portfolio_url=str(payload.portfolio_url) if payload.portfolio_url else None,
        linkedin_url=str(payload.linkedin_url) if payload.linkedin_url else None,
        github_url=str(payload.github_url) if payload.github_url else None,
        notice_period_days=payload.notice_period_days,
        experience_years=payload.experience_years,
    )
    if candidate.experience_years is None:
        candidate.experience_years = _estimate_experience_years(payload.experience)
    db.add(candidate)
    db.flush()
    _create_profile_children(db, candidate, payload)
    return candidate


def create_candidate(db: Session, user: User, payload: CandidateCreate) -> CandidateDetail:
    if user.role == UserRole.CANDIDATE:
        organization_id = _organization_id(user)
        if payload.email.casefold() != user.email.casefold():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Candidate accounts may only create a profile with their own email",
            )
        existing = db.scalar(
            select(Candidate.id).where(
                Candidate.organization_id == organization_id,
                Candidate.user_id == user.id,
            )
        )
        if existing is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Candidate profile already exists")
        linked_user = user
    else:
        organization_id = _require_candidate_manager(user)
        linked_user = None

    candidate = _insert_candidate(db, user, organization_id, payload, linked_user)
    db.commit()
    return _detail(_load_candidate(db, user, candidate.id))


def create_candidate_for_organization(
    db: Session,
    user: User,
    organization: Organization,
    payload: CandidateCreate,
) -> CandidateDetail:
    if user.role != UserRole.CANDIDATE:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Candidate role is required")
    if payload.email.casefold() != user.email.casefold():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Candidate profiles must use the authenticated account email",
        )
    existing = db.scalar(
        select(Candidate.id).where(
            Candidate.organization_id == organization.id,
            Candidate.user_id == user.id,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Candidate profile already exists")
    existing_email = db.scalar(
        select(Candidate.id).where(
            Candidate.organization_id == organization.id,
            Candidate.normalized_email == user.email.casefold(),
        )
    )
    if existing_email is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A matching profile requires organization staff verification before linking",
        )
    candidate = _insert_candidate(db, user, organization.id, payload, user)
    db.commit()
    return _detail(_load_candidate(db, user, candidate.id))


def link_candidate_account(
    db: Session,
    user: User,
    candidate_id: str,
    account_email: str,
) -> CandidateDetail:
    organization_id = _require_candidate_manager(user)
    candidate = db.scalar(
        select(Candidate).where(
            Candidate.id == candidate_id,
            Candidate.organization_id == organization_id,
            Candidate.deleted_at.is_(None),
        )
    )
    if candidate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found")
    if candidate.user_id is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Candidate profile is already linked")

    target_user = db.scalar(
        select(User).where(
            User.email == account_email.casefold(),
            User.role == UserRole.CANDIDATE,
            User.status == UserStatus.ACTIVE,
        )
    )
    if target_user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active candidate account not found")
    if candidate.normalized_email != target_user.email.casefold():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Candidate profile email must match the candidate account email",
        )
    existing_profile = db.scalar(
        select(Candidate.id).where(
            Candidate.organization_id == organization_id,
            Candidate.user_id == target_user.id,
        )
    )
    if existing_profile is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This candidate account already has a profile in the organization",
        )

    candidate.user_id = target_user.id
    candidate.account_linked_at = datetime.now(timezone.utc)
    candidate.account_linked_by_id = user.id
    candidate.updated_at = candidate.account_linked_at
    db.commit()
    return _detail(_load_candidate(db, user, candidate.id))


def _apply_filters(
    statement: Select,
    *,
    search: str | None,
    skill: str | None,
    location: str | None,
    min_experience: float | None,
    max_experience: float | None,
    education: str | None,
) -> Select:
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(or_(Candidate.full_name.ilike(term), Candidate.email.ilike(term)))
    if skill:
        skill_name = skill.strip().casefold()
        statement = statement.where(
            Candidate.skill_links.any(
                CandidateSkill.skill.has(Skill.normalized_name == skill_name)
            )
        )
    if location:
        statement = statement.where(Candidate.location.ilike(f"%{location.strip()}%"))
    if min_experience is not None:
        statement = statement.where(Candidate.experience_years >= min_experience)
    if max_experience is not None:
        statement = statement.where(Candidate.experience_years <= max_experience)
    if education:
        term = f"%{education.strip()}%"
        statement = statement.where(
            Candidate.educations.any(
                or_(
                    CandidateEducation.institution.ilike(term),
                    CandidateEducation.degree.ilike(term),
                    CandidateEducation.field_of_study.ilike(term),
                )
            )
        )
    return statement


def list_candidates(
    db: Session,
    user: User,
    *,
    page: int,
    page_size: int,
    search: str | None,
    skill: str | None,
    location: str | None,
    min_experience: float | None,
    max_experience: float | None,
    education: str | None,
    sort_by: CandidateSort,
    sort_order: Literal["asc", "desc"],
) -> PaginatedResponse[CandidateListItem]:
    if user.role == UserRole.CANDIDATE:
        base = _base_candidate_query(user)
    else:
        _require_candidate_manager(user)
        base = _base_candidate_query(user)
    base = _apply_filters(
        base,
        search=search,
        skill=skill,
        location=location,
        min_experience=min_experience,
        max_experience=max_experience,
        education=education,
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    order_column = {
        "created_at": Candidate.created_at,
        "updated_at": Candidate.updated_at,
        "name": Candidate.full_name,
        "email": Candidate.normalized_email,
        "location": Candidate.location,
        "experience_years": Candidate.experience_years,
    }[sort_by]
    direction = order_column.asc() if sort_order == "asc" else order_column.desc()
    records = db.scalars(
        base.options(*_candidate_options())
        .order_by(direction, Candidate.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse.build([_list_item(candidate) for candidate in records], total, page, page_size)


def get_candidate(db: Session, user: User, candidate_id: str) -> CandidateDetail:
    if user.role not in (UserRole.ADMIN, UserRole.RECRUITER, UserRole.CANDIDATE):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    return _detail(_load_candidate(db, user, candidate_id))


def update_candidate(
    db: Session,
    user: User,
    candidate_id: str,
    payload: CandidateUpdate,
) -> CandidateDetail:
    candidate = _load_candidate(db, user, candidate_id)
    updates = payload.model_dump(exclude_unset=True)
    if user.role == UserRole.CANDIDATE:
        if "email" in updates:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Candidate accounts cannot change profile email")
    elif user.role not in (UserRole.ADMIN, UserRole.RECRUITER):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")

    if any(updates.get(key) is None for key in ("name", "email") if key in updates):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Name and email cannot be null")
    if "email" in updates and candidate.user_id is not None:
        linked_user = db.get(User, candidate.user_id)
        if linked_user is not None and str(updates["email"]).casefold() != linked_user.email.casefold():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A linked candidate profile must keep the account email",
            )
    skill_values = updates.pop("skills", None)
    education_values = updates.pop("education", None)
    experience_values = updates.pop("experience", None)
    project_values = updates.pop("projects", None)
    certification_values = updates.pop("certifications", None)
    if "name" in updates:
        updates["full_name"] = updates.pop("name")
    if "email" in updates:
        updates["email"] = str(updates["email"])
        updates["normalized_email"] = updates["email"].casefold()
    for key in ("portfolio_url", "linkedin_url", "github_url"):
        if key in updates and updates[key] is not None:
            updates[key] = str(updates[key])
    for key, value in updates.items():
        setattr(candidate, key, value)
    if skill_values is not None:
        _replace_skills(db, candidate, skill_values)
    if education_values is not None:
        if any(item is None for item in education_values):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Education list items cannot be null")
        _replace_children(candidate, "educations", education_values, CandidateEducation)
    if experience_values is not None:
        if any(item is None for item in experience_values):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Experience list items cannot be null")
        if "experience_years" not in updates and candidate.experience_years is None:
            parsed_experience = [CandidateExperienceInput.model_validate(item) for item in experience_values]
            candidate.experience_years = _estimate_experience_years(parsed_experience)
        _replace_children(candidate, "experiences", experience_values, CandidateExperience)
    if project_values is not None:
        if any(item is None for item in project_values):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Project list items cannot be null")
        _replace_children(candidate, "projects", project_values, CandidateProject)
    if certification_values is not None:
        if any(item is None for item in certification_values):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Certification list items cannot be null",
            )
        _replace_children(
            candidate,
            "certifications",
            certification_values,
            CandidateCertification,
        )
    candidate.updated_at = datetime.now(timezone.utc)
    db.commit()
    return _detail(_load_candidate(db, user, candidate.id))


def delete_candidate(db: Session, user: User, candidate_id: str) -> None:
    _require_candidate_manager(user)
    candidate = _load_candidate(db, user, candidate_id)
    candidate.deleted_at = datetime.now(timezone.utc)
    candidate.updated_at = candidate.deleted_at
    db.commit()


def list_notes(db: Session, user: User, candidate_id: str, page: int, page_size: int) -> PaginatedResponse[CandidateNoteRead]:
    _require_candidate_manager(user)
    _load_candidate(db, user, candidate_id)
    base = select(CandidateNote).where(
        CandidateNote.organization_id == user.organization_id,
        CandidateNote.candidate_id == candidate_id,
        CandidateNote.deleted_at.is_(None),
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    notes = db.scalars(
        base.order_by(CandidateNote.created_at.desc(), CandidateNote.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse.build([CandidateNoteRead.model_validate(note) for note in notes], total, page, page_size)


def create_note(db: Session, user: User, candidate_id: str, payload: CandidateNoteCreate) -> CandidateNoteRead:
    organization_id = _require_candidate_manager(user)
    _load_candidate(db, user, candidate_id)
    note = CandidateNote(
        organization_id=organization_id,
        candidate_id=candidate_id,
        author_user_id=user.id,
        content=payload.content,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return CandidateNoteRead.model_validate(note)


def _load_note(db: Session, user: User, candidate_id: str, note_id: str) -> CandidateNote:
    note = db.scalar(
        select(CandidateNote).where(
            CandidateNote.organization_id == _require_candidate_manager(user),
            CandidateNote.candidate_id == candidate_id,
            CandidateNote.id == note_id,
            CandidateNote.deleted_at.is_(None),
        )
    )
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate note not found")
    if user.role != UserRole.ADMIN and note.author_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the note author or an admin may change this note")
    return note


def update_note(
    db: Session, user: User, candidate_id: str, note_id: str, payload: CandidateNoteUpdate
) -> CandidateNoteRead:
    note = _load_note(db, user, candidate_id, note_id)
    note.content = payload.content
    note.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(note)
    return CandidateNoteRead.model_validate(note)


def delete_note(db: Session, user: User, candidate_id: str, note_id: str) -> None:
    note = _load_note(db, user, candidate_id, note_id)
    note.deleted_at = datetime.now(timezone.utc)
    note.updated_at = note.deleted_at
    db.commit()


def add_tag(db: Session, user: User, candidate_id: str, payload: CandidateTagCreate) -> CandidateTagRead:
    organization_id = _require_candidate_manager(user)
    candidate = _load_candidate(db, user, candidate_id)
    normalized = payload.name.casefold()
    existing = db.scalar(
        select(CandidateTag).where(
            CandidateTag.organization_id == organization_id,
            CandidateTag.candidate_id == candidate.id,
            CandidateTag.normalized_name == normalized,
        )
    )
    if existing is not None:
        return CandidateTagRead.model_validate(existing)
    tag = CandidateTag(
        organization_id=organization_id,
        candidate_id=candidate.id,
        added_by_id=user.id,
        name=payload.name,
        normalized_name=normalized,
    )
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return CandidateTagRead.model_validate(tag)


def remove_tag(db: Session, user: User, candidate_id: str, tag_id: str) -> None:
    organization_id = _require_candidate_manager(user)
    _load_candidate(db, user, candidate_id)
    tag = db.scalar(
        select(CandidateTag).where(
            CandidateTag.id == tag_id,
            CandidateTag.candidate_id == candidate_id,
            CandidateTag.organization_id == organization_id,
        )
    )
    if tag is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate tag not found")
    db.delete(tag)
    db.commit()
