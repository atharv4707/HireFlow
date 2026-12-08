import logging
import os
import unicodedata
import uuid
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import IO, Literal

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import Select, and_, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.candidate import Candidate
from app.models.resume import (
    Resume,
    ResumeFileType,
    ResumeProcessingStatus,
    ResumeUploadStatus,
)
from app.models.user import User, UserRole
from app.schemas.common import PaginatedResponse
from app.schemas.resume import BulkResumeUploadItem, BulkResumeUploadRead, ResumeRead
from app.storage.resumes import ResumeStorage, StorageError

logger = logging.getLogger(__name__)
_DOCX_REQUIRED_CONTENT_TYPE = (
    b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
)
_DOCX_MAX_ENTRIES = 4096
_DOCX_MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
_DOCX_MAX_CONTENT_TYPES_BYTES = 256 * 1024

ResumeSort = Literal["uploaded_at", "version_number", "original_filename"]


def _organization_id_for_manager(user: User) -> str:
    if user.organization_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An organization must be assigned to access resumes",
        )
    return user.organization_id


def _candidate_for_user(db: Session, user: User, candidate_id: str) -> Candidate:
    query = select(Candidate).where(
        Candidate.id == candidate_id,
        Candidate.deleted_at.is_(None),
    )
    if user.role == UserRole.CANDIDATE:
        query = query.where(Candidate.user_id == user.id)
    elif user.role in (UserRole.ADMIN, UserRole.RECRUITER):
        query = query.where(Candidate.organization_id == _organization_id_for_manager(user))
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    candidate = db.scalar(query)
    if candidate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found")
    return candidate


def _resume_query(
    user: User,
    *,
    include_deleted: bool = False,
    include_deleted_candidate: bool = False,
) -> Select:
    query = select(Resume).join(
        Candidate,
        and_(
            Candidate.id == Resume.candidate_id,
            Candidate.organization_id == Resume.organization_id,
        ),
    )
    if user.role == UserRole.CANDIDATE:
        query = query.where(Candidate.user_id == user.id)
    elif user.role in (UserRole.ADMIN, UserRole.RECRUITER):
        query = query.where(Resume.organization_id == _organization_id_for_manager(user))
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    if not include_deleted_candidate:
        query = query.where(Candidate.deleted_at.is_(None))
    if not include_deleted:
        query = query.where(Resume.deleted_at.is_(None))
    return query


def _load_resume(
    db: Session,
    user: User,
    resume_id: str,
    *,
    include_deleted: bool = False,
    include_deleted_candidate: bool = False,
) -> Resume:
    resume = db.scalar(
        _resume_query(
            user,
            include_deleted=include_deleted,
            include_deleted_candidate=include_deleted_candidate,
        ).where(Resume.id == resume_id)
    )
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")
    return resume


def _safe_filename(filename: str | None) -> str:
    if filename is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A filename is required")
    normalized = unicodedata.normalize("NFC", filename).strip()
    if (
        not normalized
        or "/" in normalized
        or "\\" in normalized
        or normalized in (".", "..")
        or len(normalized) > 255
        or any(ord(char) < 32 or ord(char) == 127 for char in normalized)
    ):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid resume filename")
    return normalized


def _validate_docx(stream: IO[bytes]) -> None:
    try:
        with zipfile.ZipFile(stream) as archive:
            entries = archive.infolist()
            if len(entries) > _DOCX_MAX_ENTRIES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="DOCX archive contains too many entries",
                )
            total_uncompressed_size = 0
            names: set[str] = set()
            for entry in entries:
                parts = PurePosixPath(entry.filename).parts
                if (
                    entry.filename.startswith("/")
                    or "\\" in entry.filename
                    or ".." in parts
                    or entry.flag_bits & 0x1
                ):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Invalid DOCX archive",
                    )
                total_uncompressed_size += entry.file_size
                names.add(entry.filename)
            if total_uncompressed_size > _DOCX_MAX_UNCOMPRESSED_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="DOCX archive expands beyond the supported size",
                )
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="File is not a valid DOCX document",
                )
            content_types_info = archive.getinfo("[Content_Types].xml")
            if content_types_info.file_size > _DOCX_MAX_CONTENT_TYPES_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Invalid DOCX content types",
                )
            with archive.open(content_types_info) as content_types_file:
                content_types = content_types_file.read(_DOCX_MAX_CONTENT_TYPES_BYTES + 1)
            if _DOCX_REQUIRED_CONTENT_TYPE not in content_types:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="File is not a valid DOCX document",
                )
    except HTTPException:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        OSError,
        KeyError,
        RuntimeError,
        EOFError,
        zlib.error,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="File is not a valid DOCX document",
        ) from exc
    finally:
        stream.seek(0)


def _validated_upload(upload: UploadFile) -> tuple[str, ResumeFileType, str, int]:
    filename = _safe_filename(upload.filename)
    extension = PurePosixPath(filename).suffix.casefold()
    stream = upload.file
    try:
        stream.seek(0, os.SEEK_END)
        file_size = stream.tell()
        stream.seek(0)
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unable to inspect uploaded file",
        ) from exc

    max_size = get_settings().resume_max_upload_bytes
    if file_size > max_size:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Resume exceeds the configured maximum file size",
        )
    if file_size == 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Resume file is empty")

    header = stream.read(1024)
    stream.seek(0)
    if b"%PDF-" in header:
        file_type = ResumeFileType.PDF
        content_type = "application/pdf"
        if extension != ".pdf":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Filename extension does not match the detected file type",
            )
    elif header.startswith(b"PK"):
        if extension != ".docx":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Filename extension does not match the detected file type",
            )
        _validate_docx(stream)
        file_type = ResumeFileType.DOCX
        content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only valid PDF and DOCX resumes are accepted",
        )
    return filename, file_type, content_type, file_size


def _resume_read(resume: Resume) -> ResumeRead:
    return ResumeRead.model_validate(resume)


def upload_resume(
    db: Session,
    storage: ResumeStorage,
    user: User,
    candidate_id: str,
    upload: UploadFile,
) -> ResumeRead:
    candidate = _candidate_for_user(db, user, candidate_id)
    filename, file_type, content_type, file_size = _validated_upload(upload)
    db.scalar(
        select(Candidate.id)
        .where(Candidate.id == candidate.id)
        .with_for_update()
    )
    current_version = db.scalar(
        select(func.max(Resume.version_number)).where(
            Resume.organization_id == candidate.organization_id,
            Resume.candidate_id == candidate.id,
        )
    ) or 0
    resume = Resume(
        organization_id=candidate.organization_id,
        candidate_id=candidate.id,
        uploaded_by_id=user.id,
        original_filename=filename,
        storage_key=(
            f"organizations/{candidate.organization_id}/candidates/"
            f"{candidate.id}/{uuid.uuid4().hex}"
        ),
        file_type=file_type,
        file_size_bytes=file_size,
        version_number=current_version + 1,
        upload_status=ResumeUploadStatus.UPLOADING,
        processing_status=ResumeProcessingStatus.NOT_STARTED,
        is_active=False,
    )
    db.add(resume)
    db.commit()
    db.refresh(resume)
    resume_id = resume.id

    try:
        upload.file.seek(0)
        storage.put(resume.storage_key, upload.file, content_type)
    except StorageError as exc:
        try:
            storage.delete(resume.storage_key)
        except StorageError:
            logger.warning("Unable to clean up failed resume upload id=%s", resume.id)
        resume.upload_status = ResumeUploadStatus.FAILED
        db.commit()
        logger.warning("Resume upload failed id=%s", resume.id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Resume storage is temporarily unavailable",
        ) from exc

    try:
        db.scalar(
            select(Candidate.id)
            .where(Candidate.id == candidate.id)
            .with_for_update()
        )
        active_resumes = db.scalars(
            select(Resume).where(
                Resume.organization_id == candidate.organization_id,
                Resume.candidate_id == candidate.id,
                Resume.is_active.is_(True),
                Resume.deleted_at.is_(None),
            )
        ).all()
        active_version = max((item.version_number for item in active_resumes), default=0)
        resume.upload_status = ResumeUploadStatus.AVAILABLE
        if resume.version_number > active_version:
            for active_resume in active_resumes:
                active_resume.is_active = False
            db.flush()
            resume.is_active = True
        db.commit()
        db.refresh(resume)
    except SQLAlchemyError as exc:
        logger.exception("Resume metadata finalization failed id=%s", resume_id)
        db.rollback()
        try:
            storage.delete(resume.storage_key)
        except StorageError:
            logger.warning("Unable to clean up uncommitted resume object id=%s", resume_id)
        failed_resume = db.get(Resume, resume_id)
        if failed_resume is not None:
            failed_resume.upload_status = ResumeUploadStatus.FAILED
            failed_resume.is_active = False
            try:
                db.commit()
            except SQLAlchemyError:
                db.rollback()
                logger.warning("Unable to mark failed resume upload id=%s", resume_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Resume metadata could not be finalized",
        ) from exc
    return _resume_read(resume)


def upload_resume_batch(
    db: Session,
    storage: ResumeStorage,
    user: User,
    candidate_id: str,
    uploads: list[UploadFile],
) -> BulkResumeUploadRead:
    _candidate_for_user(db, user, candidate_id)
    results: list[BulkResumeUploadItem] = []
    for upload in uploads:
        filename = upload.filename or "unnamed"
        try:
            resume = upload_resume(db, storage, user, candidate_id, upload)
        except HTTPException as exc:
            results.append(
                BulkResumeUploadItem(
                    filename=filename,
                    success=False,
                    resume=None,
                    status_code=exc.status_code,
                    error=exc.detail if isinstance(exc.detail, str) else "Resume upload failed",
                )
            )
        else:
            results.append(
                BulkResumeUploadItem(
                    filename=resume.original_filename,
                    success=True,
                    resume=resume,
                    status_code=None,
                    error=None,
                )
            )
    uploaded_count = sum(item.success for item in results)
    return BulkResumeUploadRead(
        results=results,
        uploaded=uploaded_count,
        failed=len(results) - uploaded_count,
    )


def list_candidate_resumes(
    db: Session,
    user: User,
    candidate_id: str,
    *,
    page: int,
    page_size: int,
    sort_by: ResumeSort,
    sort_order: Literal["asc", "desc"],
) -> PaginatedResponse[ResumeRead]:
    candidate = _candidate_for_user(db, user, candidate_id)
    query = select(Resume).where(
        Resume.organization_id == candidate.organization_id,
        Resume.candidate_id == candidate.id,
        Resume.deleted_at.is_(None),
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    order_column = {
        "uploaded_at": Resume.uploaded_at,
        "version_number": Resume.version_number,
        "original_filename": Resume.original_filename,
    }[sort_by]
    direction = order_column.asc() if sort_order == "asc" else order_column.desc()
    resumes = db.scalars(
        query.order_by(direction, Resume.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse.build(
        [_resume_read(resume) for resume in resumes],
        total,
        page,
        page_size,
    )


def get_resume(db: Session, user: User, resume_id: str) -> ResumeRead:
    return _resume_read(_load_resume(db, user, resume_id))


def get_resume_record(db: Session, user: User, resume_id: str) -> Resume:
    return _load_resume(db, user, resume_id)


def open_resume(
    db: Session,
    storage: ResumeStorage,
    user: User,
    resume_id: str,
) -> tuple[ResumeRead, IO[bytes], int]:
    resume = _load_resume(db, user, resume_id)
    if resume.upload_status != ResumeUploadStatus.AVAILABLE:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume content is not available",
        )
    try:
        stream, size = storage.get(resume.storage_key)
    except StorageError as exc:
        logger.warning("Unable to retrieve stored resume id=%s", resume.id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Resume storage is temporarily unavailable",
        ) from exc
    return _resume_read(resume), stream, size


def activate_resume(db: Session, user: User, resume_id: str) -> ResumeRead:
    if user.role != UserRole.CANDIDATE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the candidate can select an active resume",
        )
    resume = _load_resume(db, user, resume_id)
    if resume.upload_status != ResumeUploadStatus.AVAILABLE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only an available resume can be activated",
        )
    db.scalar(
        select(Candidate.id)
        .where(
            Candidate.id == resume.candidate_id,
            Candidate.organization_id == resume.organization_id,
        )
        .with_for_update()
    )
    active_resumes = db.scalars(
        select(Resume).where(
            Resume.organization_id == resume.organization_id,
            Resume.candidate_id == resume.candidate_id,
            Resume.is_active.is_(True),
            Resume.deleted_at.is_(None),
        )
    ).all()
    for active_resume in active_resumes:
        active_resume.is_active = False
    db.flush()
    resume.is_active = True
    db.commit()
    db.refresh(resume)
    return _resume_read(resume)


def delete_resume(
    db: Session,
    storage: ResumeStorage,
    user: User,
    resume_id: str,
) -> None:
    if user.role != UserRole.CANDIDATE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the candidate can delete a resume",
        )
    resume = _load_resume(
        db,
        user,
        resume_id,
        include_deleted=True,
        include_deleted_candidate=True,
    )
    if resume.upload_status not in (
        ResumeUploadStatus.DELETE_PENDING,
        ResumeUploadStatus.DELETED,
    ):
        db.scalar(
            select(Candidate.id)
            .where(
                Candidate.id == resume.candidate_id,
                Candidate.organization_id == resume.organization_id,
            )
            .with_for_update()
        )
        was_active = resume.is_active
        resume.is_active = False
        resume.deleted_at = datetime.now(timezone.utc)
        resume.upload_status = ResumeUploadStatus.DELETE_PENDING
        db.flush()
        if was_active:
            fallback = db.scalar(
                select(Resume)
                .where(
                    Resume.organization_id == resume.organization_id,
                    Resume.candidate_id == resume.candidate_id,
                    Resume.id != resume.id,
                    Resume.upload_status == ResumeUploadStatus.AVAILABLE,
                    Resume.deleted_at.is_(None),
                )
                .order_by(Resume.version_number.desc())
                .with_for_update()
            )
            if fallback is not None:
                fallback.is_active = True
        db.commit()

    try:
        storage.delete(resume.storage_key)
    except StorageError as exc:
        logger.warning("Resume deletion pending storage cleanup id=%s", resume.id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Resume is inaccessible but storage cleanup must be retried",
        ) from exc
    resume.upload_status = ResumeUploadStatus.DELETED
    db.commit()
