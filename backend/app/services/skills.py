from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Skill


def get_or_create_skill(db: Session, name: str) -> Skill:
    normalized = name.casefold()
    skill = db.scalar(select(Skill).where(Skill.normalized_name == normalized))
    if skill is None:
        skill = Skill(name=name, normalized_name=normalized)
        db.add(skill)
        db.flush()
    return skill
