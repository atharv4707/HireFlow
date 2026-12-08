from collections.abc import Iterator
from typing import IO, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.resume import ResumeFileType
from app.models.user import User, UserRole
from app.schemas.common import PaginatedResponse
from app.schemas.resume import BulkResumeUploadRead, ResumeRead
from app.services import resumes as resume_service
from app.storage.factory import get_resume_storage
from app.storage.resumes import ResumeStorage

router = APIRouter(tags=["resumes"])
RESUME_ROLES = (UserRole.ADMIN, UserRole.RECRUITER, UserRole.CANDIDATE)
ResumeSort = Literal["uploaded_at", "version_number", "original_filename"]


def _stream_chunks(stream: IO[bytes]) -> Iterator[bytes]:
    try:
        while chunk := stream.read(64 * 1024):
            yield chunk
    finally:
        stream.close()


def _file_response(
    metadata: ResumeRead,
    stream: IO[bytes],
    file_size: int,
    *,
    preview: bool,
) -> StreamingResponse:
    content_type = (
        "application/pdf"
        if metadata.file_type == ResumeFileType.PDF
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    disposition = "inline" if preview else "attachment"
    filename = quote(metadata.original_filename, safe="")
    return StreamingResponse(
        _stream_chunks(stream),
        media_type=content_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{filename}",
            "Content-Length": str(file_size),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            **({"Content-Security-Policy": "sandbox"} if preview else {}),
        },
    )


@router.post(
    "/candidates/{candidate_id}/resumes",
    response_model=ResumeRead,
    status_code=status.HTTP_201_CREATED,
    responses={413: {"description": "Resume exceeds the configured maximum size"}},
)
def upload_resume(
    candidate_id: str,
    file: UploadFile = File(description="PDF or DOCX resume; maximum size is configured by the server"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*RESUME_ROLES)),
    storage: ResumeStorage = Depends(get_resume_storage),
) -> ResumeRead:
    """Upload a new resume version for an owned profile or a same-organization candidate."""
    return resume_service.upload_resume(db, storage, current_user, candidate_id, file)


@router.post(
    "/candidates/{candidate_id}/resumes/bulk",
    response_model=BulkResumeUploadRead,
    responses={413: {"description": "Resume upload batch exceeds the configured request size"}},
)
def upload_resume_batch(
    candidate_id: str,
    files: list[UploadFile] = File(description="Between 2 and 10 PDF or DOCX resumes"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*RESUME_ROLES)),
    storage: ResumeStorage = Depends(get_resume_storage),
) -> BulkResumeUploadRead:
    """Upload multiple resume versions for one owned candidate profile."""
    if not 2 <= len(files) <= 10:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Bulk upload requires between 2 and 10 files",
        )
    return resume_service.upload_resume_batch(
        db, storage, current_user, candidate_id, files
    )


@router.get(
    "/candidates/{candidate_id}/resumes",
    response_model=PaginatedResponse[ResumeRead],
)
def list_candidate_resumes(
    candidate_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    sort_by: ResumeSort = "version_number",
    sort_order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*RESUME_ROLES)),
) -> PaginatedResponse[ResumeRead]:
    """List resume versions for an owned profile or a same-organization candidate."""
    return resume_service.list_candidate_resumes(
        db,
        current_user,
        candidate_id,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/resumes/{resume_id}", response_model=ResumeRead)
def read_resume(
    resume_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*RESUME_ROLES)),
) -> ResumeRead:
    """Read resume metadata within the caller's ownership or organization scope."""
    return resume_service.get_resume(db, current_user, resume_id)


@router.get("/resumes/{resume_id}/download")
def download_resume(
    resume_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*RESUME_ROLES)),
    storage: ResumeStorage = Depends(get_resume_storage),
) -> StreamingResponse:
    """Stream a private resume object after checking candidate ownership or tenant access."""
    metadata, stream, file_size = resume_service.open_resume(
        db, storage, current_user, resume_id
    )
    return _file_response(metadata, stream, file_size, preview=False)


@router.get("/resumes/{resume_id}/preview")
def preview_resume(
    resume_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*RESUME_ROLES)),
    storage: ResumeStorage = Depends(get_resume_storage),
) -> StreamingResponse:
    """Stream a private PDF inline; DOCX files must use the download endpoint."""
    metadata = resume_service.get_resume(db, current_user, resume_id)
    if metadata.file_type != ResumeFileType.PDF:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Inline preview is available for PDF resumes only",
        )
    metadata, stream, file_size = resume_service.open_resume(
        db, storage, current_user, resume_id
    )
    return _file_response(metadata, stream, file_size, preview=True)


@router.post("/resumes/{resume_id}/activate", response_model=ResumeRead)
def activate_resume(
    resume_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.CANDIDATE)),
) -> ResumeRead:
    """Set one of the authenticated candidate's available versions as active."""
    return resume_service.activate_resume(db, current_user, resume_id)


@router.delete("/resumes/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resume(
    resume_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.CANDIDATE)),
    storage: ResumeStorage = Depends(get_resume_storage),
) -> Response:
    """Soft-delete an owned resume and remove its private stored object."""
    resume_service.delete_resume(db, storage, current_user, resume_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
