from functools import lru_cache

from app.core.config import get_settings
from app.storage.local import LocalResumeStorage
from app.storage.resumes import ResumeStorage
from app.storage.s3 import S3ResumeStorage


@lru_cache(maxsize=1)
def get_resume_storage() -> ResumeStorage:
    settings = get_settings()
    if settings.resume_storage_backend == "local":
        return LocalResumeStorage(settings.resume_local_storage_path)
    if settings.resume_s3_bucket is None or settings.resume_s3_region is None:
        raise RuntimeError("S3 resume storage requires a bucket and region")
    return S3ResumeStorage(
        bucket=settings.resume_s3_bucket,
        region=settings.resume_s3_region,
        endpoint_url=settings.resume_s3_endpoint_url,
        prefix=settings.resume_s3_prefix,
    )
