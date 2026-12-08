from app.storage.factory import get_resume_storage
from app.storage.resumes import ResumeStorage, StorageError, StorageNotFound

__all__ = ["ResumeStorage", "StorageError", "StorageNotFound", "get_resume_storage"]
