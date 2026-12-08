import logging
import uuid
from datetime import datetime, timedelta, timezone
from io import BytesIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.job import Skill
from app.models.resume import (
    Resume,
    ResumeParseAttempt,
    ResumeParseAttemptStatus,
    ResumeProcessingStatus,
    ResumeUploadStatus,
)
from app.parsing.extractors import extract_structured_resume
from app.parsing.text_extraction import ResumeTextError, extract_resume_text
from app.storage.factory import get_resume_storage
from app.storage.resumes import StorageError
from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)
_PROCESSING_LEASE = timedelta(minutes=5)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_stale(started_at: datetime | None, now: datetime) -> bool:
    if started_at is None:
        return True
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    return now - started_at >= _PROCESSING_LEASE


def _locked_attempt(db: Session, attempt_id: str) -> ResumeParseAttempt | None:
    return db.scalar(
        select(ResumeParseAttempt)
        .where(ResumeParseAttempt.id == attempt_id)
        .with_for_update(of=ResumeParseAttempt)
    )


def _locked_resume(db: Session, attempt: ResumeParseAttempt) -> Resume | None:
    return db.scalar(
        select(Resume)
        .where(
            Resume.id == attempt.resume_id,
            Resume.organization_id == attempt.organization_id,
        )
        .with_for_update(of=Resume)
    )


def _latest_attempt_id(db: Session, resume: Resume) -> str | None:
    return db.scalar(
        select(ResumeParseAttempt.id)
        .where(
            ResumeParseAttempt.organization_id == resume.organization_id,
            ResumeParseAttempt.resume_id == resume.id,
        )
        .order_by(ResumeParseAttempt.attempt_number.desc())
        .limit(1)
    )


def _mark_failed(
    db: Session,
    attempt_id: str,
    processing_token: str,
    error_code: str,
) -> None:
    attempt = _locked_attempt(db, attempt_id)
    if attempt is None or attempt.processing_token != processing_token:
        db.rollback()
        return
    resume = _locked_resume(db, attempt)
    if resume is None:
        db.rollback()
        return
    attempt.status = ResumeParseAttemptStatus.FAILED
    attempt.completed_at = _now()
    attempt.error_code = error_code
    attempt.processing_token = None
    resume.processing_status = ResumeProcessingStatus.FAILED
    db.commit()


@celery_app.task(
    bind=True,
    name="app.worker.tasks.process_resume_parse",
    max_retries=2,
    acks_late=True,
)
def process_resume_parse(self, attempt_id: str) -> None:
    settings = get_settings()
    processing_token = uuid.uuid4().hex

    with SessionLocal() as db:
        attempt = _locked_attempt(db, attempt_id)
        if attempt is None:
            return
        now = _now()
        if attempt.status == ResumeParseAttemptStatus.PROCESSING:
            if not _is_stale(attempt.started_at, now):
                db.rollback()
                return
        elif attempt.status != ResumeParseAttemptStatus.QUEUED:
            db.rollback()
            return

        resume = _locked_resume(db, attempt)
        if resume is None:
            db.rollback()
            return
        if attempt.id != _latest_attempt_id(db, resume):
            db.rollback()
            return
        if resume.upload_status != ResumeUploadStatus.AVAILABLE or resume.deleted_at is not None:
            attempt.status = ResumeParseAttemptStatus.FAILED
            attempt.completed_at = now
            attempt.error_code = "resume_unavailable"
            attempt.processing_token = None
            resume.processing_status = ResumeProcessingStatus.FAILED
            db.commit()
            return

        attempt.status = ResumeParseAttemptStatus.PROCESSING
        attempt.started_at = now
        attempt.processing_token = processing_token
        attempt.error_code = None
        resume.processing_status = ResumeProcessingStatus.PROCESSING
        db.commit()
        file_type = resume.file_type
        storage_key = resume.storage_key
        expected_size = resume.file_size_bytes

    try:
        stream, storage_size = get_resume_storage().get(storage_key)
        with stream:
            content = stream.read(settings.resume_max_upload_bytes + 1)
        if (
            storage_size != expected_size
            or len(content) != expected_size
            or len(content) > settings.resume_max_upload_bytes
        ):
            raise ResumeTextError("stored_file_size_mismatch")
        text = extract_resume_text(file_type, content)
    except StorageError as exc:
        if self.request.retries < self.max_retries:
            with SessionLocal() as db:
                attempt = _locked_attempt(db, attempt_id)
                resume = _locked_resume(db, attempt) if attempt is not None else None
                if (
                    attempt is not None
                    and resume is not None
                    and attempt.processing_token == processing_token
                ):
                    attempt.status = ResumeParseAttemptStatus.QUEUED
                    attempt.processing_token = None
                    attempt.started_at = None
                    resume.processing_status = ResumeProcessingStatus.QUEUED
                    db.commit()
                else:
                    db.rollback()
            raise self.retry(exc=exc, countdown=2**self.request.retries)
        with SessionLocal() as db:
            _mark_failed(db, attempt_id, processing_token, "storage_unavailable")
        logger.warning("Resume parsing storage failure attempt_id=%s", attempt_id)
        return
    except ResumeTextError as exc:
        with SessionLocal() as db:
            _mark_failed(db, attempt_id, processing_token, exc.code)
        logger.warning(
            "Resume parsing content rejected attempt_id=%s code=%s",
            attempt_id,
            exc.code,
        )
        return

    with SessionLocal() as db:
        known_skills = db.scalars(select(Skill.name).order_by(Skill.normalized_name)).all()
    extraction = extract_structured_resume(text, known_skills, settings)

    with SessionLocal() as db:
        attempt = _locked_attempt(db, attempt_id)
        if (
            attempt is None
            or attempt.processing_token != processing_token
            or attempt.status != ResumeParseAttemptStatus.PROCESSING
        ):
            db.rollback()
            return
        resume = _locked_resume(db, attempt)
        if resume is None or attempt.id != _latest_attempt_id(db, resume):
            db.rollback()
            return
        attempt.status = ResumeParseAttemptStatus.COMPLETED
        attempt.completed_at = _now()
        attempt.extracted_data = extraction.model_dump(mode="json")
        attempt.processing_token = None
        resume.processing_status = ResumeProcessingStatus.COMPLETED
        db.commit()
    logger.info("Resume parsing completed attempt_id=%s", attempt_id)
