# HireFlow ATS

HireFlow is a multi-tenant applicant tracking system with a React/Vite frontend and a FastAPI backend. It covers the core recruiter and candidate workflows from job posting through applications, resume review, interviews, and hiring stages.

## What is built

- JWT sign-in, refresh, role-based access, organization-aware candidate registration, and tenant-scoped API access.
- Organization settings and a read-only staff roster.
- Job creation/editing, skills, experience/location/salary fields, public careers listings, and candidate applications/withdrawals.
- Candidate profiles with structured skills, education, experience, projects, certifications, tags, and recruiter notes.
- Application search, filtering, pagination, duplicate prevention, status history, stage transitions, and pipeline counts.
- Private PDF/DOCX resume upload, versioning, download/preview authorization, deterministic structured parsing, optional OpenAI-compatible provider support, and explicit review/approval.
- Partial-success batch upload of 2–10 PDF/DOCX resume versions for an existing candidate profile; each file still receives the normal validation and tenant checks.
- Explainable baseline job-applicant ranking at `GET /api/v1/jobs/{job_id}/matches`, including score, factors, reasons, and filters. This is a deterministic heuristic—not a validated ML model.
- Interview scheduling, meeting-link storage, feedback, recipient-scoped in-app notifications, and current-count analytics with CSV export.
- Public welcome page with product overview, sign-in, candidate sign-up, and careers links; connected recruiter, candidate, and public careers screens with loading/error states.

## Coverage by project track

| Track | Coverage | What is present / what remains |
|---|---|---|
| 1. Frontend | Substantial, incomplete | Recruiter, candidate, careers, pipeline, resume, interview, notification, and settings screens use backend APIs. Full mobile/accessibility review and broader UI coverage remain. |
| 2. Backend and APIs | Substantial, incomplete | Auth/RBAC, tenant-scoped jobs/candidates/applications/pipeline/resumes/interviews/notifications, pagination, validation, and OpenAPI. Full admin user invitations/role administration and production operational controls remain. |
| 3. Resume parsing and matching | Partial | PDF/DOCX extraction and structured parsing exist; a transparent skills/experience/location ranking baseline is now available. OCR, semantic matching, JD parsing, recruiter-labelled accuracy evaluation, and score calibration remain. |
| 4. Database and search | Partial | SQLAlchemy models, Alembic migrations, constraints, and indexes exist. pgvector search, 10k/100k datasets, query benchmarks, and live PostgreSQL validation remain. |
| 5. Integrations and automation | Partial | Batch uploads for resumes on an existing candidate, interview scheduling, in-app notifications, and a basic job-count CSV export exist. Bulk candidate intake, email delivery/templates, calendar-provider integration, webhooks, and richer exports remain. |
| 6. DevOps, QA, and security | Partial | Docker Compose includes PostgreSQL, Redis, API, worker, and frontend; a GitHub Actions workflow and tenant/RBAC tests are present. CI execution on a remote repository, full security/privacy review, monitoring, staging, production deployment, and live-service validation remain. |

No track should be considered complete against all of its listed deliverables yet.

## Run locally

### Docker Compose

The Compose stack is defined in `backend/docker-compose.yml` and includes PostgreSQL, Redis, the API, a resume worker, and the Vite frontend.

```powershell
docker compose -f backend/docker-compose.yml up --build
```

On a clean database, apply migrations in another terminal:

```powershell
docker compose -f backend/docker-compose.yml run --rm api alembic upgrade head
```

The frontend is served at `http://localhost:5173`, the API at `http://localhost:8000`, and OpenAPI docs at `http://localhost:8000/docs`. Set `VITE_PUBLIC_ORGANIZATION_SLUG` in the root `.env` (based on `.env.example`) to show a specific organization's careers portal. The Compose credentials are for local development only; do not reuse them outside a disposable development environment.

### Run frontend and backend separately

For the backend, follow `backend/README.md`, copy `backend/.env.example` to `backend/.env`, configure a development PostgreSQL URL and a strong local JWT secret, install the backend package, run `alembic upgrade head`, then start Uvicorn.

For the frontend:

```powershell
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Vite proxies `/api` to the backend. `VITE_PUBLIC_ORGANIZATION_SLUG` is a public organization locator, not an authorization credential.

## Tests and checks

```powershell
# Frontend type-check and production build
npm run build

# Backend tests and Python compilation
Set-Location backend
python -m pip install -e .
python -m pip install pytest
python -m pytest -q
python -m compileall -q app tests
```

Backend tests use an isolated SQLite test database unless configured otherwise. Passing them does not establish PostgreSQL migration or production-service compatibility.

## Remaining before submission

- Bulk resume intake with a safe candidate-identification/review workflow.
- OCR and a ground-truth parser evaluation demonstrating the 90% target.
- JD parsing and semantic/skill-based matching quality evaluation against recruiter decisions; the current score is an uncalibrated baseline.
- Matching/filter performance measurements demonstrating the 300 ms target at the intended data volume.
- Safe bulk candidate intake that identifies or creates candidate profiles from multiple incoming resumes.
- Email templates and delivery, calendar-provider integration, webhooks, and richer report exports.
- Full analytics including time-to-hire measures; impact evaluation for the screening-time target.
- pgvector search, synthetic scale datasets/benchmarks, and live PostgreSQL migration/integration checks.
- Security/privacy review, monitoring, and staging/production configuration.
- Team workflow requirements: a real Git repository with `main`/`develop`/feature branches, reviewed PRs, and staging deployment. This workspace has not completed that review/merge/deployment process.

## Validation status

Latest workspace checks: **39 backend tests passed** against the isolated SQLite test database; Python compilation passed; `npm run build` passed; OpenAPI generation passed with 56 paths, including batch resume upload; and the Alembic revision graph reports `20261208_010` as head. The frontend build emits existing large-chunk and dependency directive warnings.

Docker is not installed here, so Compose parsing/startup and live PostgreSQL validation could not be performed. Redis/Celery broker processing, S3-compatible storage, an external LLM, email/calendar providers, CI on a remote repository, and staging/production deployment have not been validated live. Do not treat this local demo as production-ready.
