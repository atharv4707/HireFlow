from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.middleware import ResumeUploadSizeLimitMiddleware
from app.api.routers import (
    applications,
    auth,
    candidates,
    health,
    interviews,
    matching,
    notifications,
    jobs,
    onboarding,
    organization,
    pipeline,
    rbac,
    resume_parsing,
    resumes,
)
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    debug=settings.debug,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    ResumeUploadSizeLimitMiddleware,
    max_file_size=settings.resume_max_upload_bytes,
)

app.include_router(health.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(onboarding.router, prefix="/api/v1")
app.include_router(resumes.router, prefix="/api/v1")
app.include_router(resume_parsing.router, prefix="/api/v1")
app.include_router(rbac.router, prefix="/api/v1")
app.include_router(jobs.router, prefix="/api/v1")
app.include_router(jobs.public_router, prefix="/api/v1")
app.include_router(jobs.organization_public_router, prefix="/api/v1")
app.include_router(candidates.router, prefix="/api/v1")
app.include_router(applications.router, prefix="/api/v1")
app.include_router(applications.public_router, prefix="/api/v1")
app.include_router(pipeline.router, prefix="/api/v1")
app.include_router(interviews.router, prefix="/api/v1")
app.include_router(matching.router, prefix="/api/v1")
app.include_router(organization.router, prefix="/api/v1")
app.include_router(notifications.router, prefix="/api/v1")
