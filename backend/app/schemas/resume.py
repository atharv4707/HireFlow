from datetime import datetime

from app.models.resume import ResumeFileType, ResumeProcessingStatus, ResumeUploadStatus
from app.schemas.common import APIModel


class ResumeRead(APIModel):
    id: str
    candidate_id: str
    uploaded_by_id: str
    original_filename: str
    file_type: ResumeFileType
    file_size_bytes: int
    version_number: int
    upload_status: ResumeUploadStatus
    processing_status: ResumeProcessingStatus
    is_active: bool
    uploaded_at: datetime
    created_at: datetime
    updated_at: datetime


class BulkResumeUploadItem(APIModel):
    filename: str
    success: bool
    resume: ResumeRead | None
    status_code: int | None
    error: str | None


class BulkResumeUploadRead(APIModel):
    results: list[BulkResumeUploadItem]
    uploaded: int
    failed: int
