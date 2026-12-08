import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    JSON,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class ResumeFileType(str, enum.Enum):
    PDF = "pdf"
    DOCX = "docx"


class ResumeUploadStatus(str, enum.Enum):
    UPLOADING = "uploading"
    AVAILABLE = "available"
    FAILED = "failed"
    DELETE_PENDING = "delete_pending"
    DELETED = "deleted"


class ResumeProcessingStatus(str, enum.Enum):
    NOT_STARTED = "not_started"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ResumeParseAttemptStatus(str, enum.Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class Resume(Base):
    __tablename__ = "resumes"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_resume_org_id"),
        UniqueConstraint(
            "organization_id",
            "candidate_id",
            "version_number",
            name="uq_resume_candidate_version",
        ),
        UniqueConstraint("storage_key", name="uq_resume_storage_key"),
        CheckConstraint("file_size_bytes > 0", name="ck_resume_file_size_positive"),
        CheckConstraint("version_number > 0", name="ck_resume_version_positive"),
        CheckConstraint(
            "NOT is_active OR (upload_status = 'available' AND deleted_at IS NULL)",
            name="ck_resume_active_available",
        ),
        CheckConstraint(
            "(deleted_at IS NULL AND upload_status NOT IN ('delete_pending', 'deleted')) OR "
            "(deleted_at IS NOT NULL AND upload_status IN ('delete_pending', 'deleted'))",
            name="ck_resume_deleted_status",
        ),
        ForeignKeyConstraint(
            ["organization_id", "candidate_id"],
            ["candidates.organization_id", "candidates.id"],
            ondelete="RESTRICT",
        ),
        Index(
            "uq_resume_active_candidate",
            "organization_id",
            "candidate_id",
            unique=True,
            postgresql_where=text("is_active IS TRUE AND deleted_at IS NULL"),
            sqlite_where=text("is_active IS 1 AND deleted_at IS NULL"),
        ),
        Index("ix_resumes_org_candidate", "organization_id", "candidate_id"),
        Index("ix_resumes_upload_status", "upload_status"),
        Index("ix_resumes_uploaded_at", "uploaded_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    candidate_id: Mapped[str] = mapped_column(String(36), nullable=False)
    uploaded_by_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    file_type: Mapped[ResumeFileType] = mapped_column(
        Enum(
            ResumeFileType,
            name="resume_file_type",
            native_enum=True,
            values_callable=lambda enum_type: [item.value for item in enum_type],
        ),
        nullable=False,
    )
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    version_number: Mapped[int] = mapped_column(nullable=False)
    upload_status: Mapped[ResumeUploadStatus] = mapped_column(
        Enum(
            ResumeUploadStatus,
            name="resume_upload_status",
            native_enum=True,
            values_callable=lambda enum_type: [item.value for item in enum_type],
        ),
        default=ResumeUploadStatus.UPLOADING,
        server_default=text("'uploading'"),
        nullable=False,
    )
    processing_status: Mapped[ResumeProcessingStatus] = mapped_column(
        Enum(
            ResumeProcessingStatus,
            name="resume_processing_status",
            native_enum=True,
            values_callable=lambda enum_type: [item.value for item in enum_type],
        ),
        default=ResumeProcessingStatus.NOT_STARTED,
        server_default=text("'not_started'"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResumeParseAttempt(Base):
    __tablename__ = "resume_parse_attempts"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "resume_id",
            "attempt_number",
            name="uq_resume_parse_attempt_number",
        ),
        CheckConstraint("attempt_number > 0", name="ck_resume_parse_attempt_positive"),
        ForeignKeyConstraint(
            ["organization_id", "resume_id"],
            ["resumes.organization_id", "resumes.id"],
            ondelete="CASCADE",
        ),
        Index(
            "uq_resume_parse_active_attempt",
            "organization_id",
            "resume_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'processing')"),
            sqlite_where=text("status IN ('queued', 'processing')"),
        ),
        Index("ix_resume_parse_attempt_org_resume", "organization_id", "resume_id"),
        Index("ix_resume_parse_attempt_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    resume_id: Mapped[str] = mapped_column(String(36), nullable=False)
    requested_by_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[ResumeParseAttemptStatus] = mapped_column(
        Enum(
            ResumeParseAttemptStatus,
            name="resume_parse_status",
            native_enum=True,
            values_callable=lambda enum_type: [item.value for item in enum_type],
        ),
        nullable=False,
    )
    parser_version: Mapped[str] = mapped_column(String(100), nullable=False)
    processing_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extracted_data: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    reviewed_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_fields: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
