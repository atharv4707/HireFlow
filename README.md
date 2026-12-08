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

## Deploy to Vercel

The root `vercel.json` defines two services in one Vercel project. `app` builds the Vite frontend into `dist`; `backend` runs the FastAPI application from `backend/app/main.py`. Public requests under `/api/*` go to the backend, and all other paths go to the frontend, whose service rewrite supports React Router routes. The `resume-worker` Celery process is a Vercel daemon and receives no public HTTP traffic. No Vercel service binding is needed: the browser calls the public same-origin `/api/v1` route, while the worker connects directly to the database, Redis, and object storage using environment variables.

Before deploying, enable Vercel Services and provide managed PostgreSQL, Redis, and S3-compatible object storage. Local filesystem resume storage is not persistent on Vercel. Add these project environment variables in Vercel (never commit production secrets):

| Variable | Used by | Value |
|---|---|---|
| `VITE_PUBLIC_ORGANIZATION_SLUG` | Frontend build | The public slug for the organization created below |
| `VITE_API_URL` | Frontend build | `/api/v1` (the same-origin API route) |
| `DATABASE_URL` | Backend and worker | Production PostgreSQL URL using the `postgresql+psycopg://` scheme |
| `JWT_SECRET_KEY` | Backend | A unique, randomly generated secret of at least 64 characters |
| `APP_ENV` | Backend | `production` |
| `DEBUG` | Backend | `false` |
| `CORS_ORIGINS` | Backend | Your exact production origin, such as `https://hireflow.example.com` |
| `REDIS_URL` | Backend and worker | Production Redis URL; use TLS (`rediss://`) when required by the provider |
| `RESUME_STORAGE_BACKEND` | Backend and worker | `s3` |
| `RESUME_S3_BUCKET`, `RESUME_S3_REGION` | Backend and worker | Your private object storage bucket and region |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Backend and worker | Credentials scoped to the resume bucket; use an endpoint variable too if your provider requires it |

After the first deployment has its production environment variables, run the migrations once against the production database from a trusted machine with the backend dependencies installed:

```powershell
Set-Location backend
$env:DATABASE_URL = "<production PostgreSQL URL>"
alembic upgrade head
```

Create the initial organization and admin account in that migrated database. The script prompts for the admin password and refuses to overwrite an existing organization slug or email:

```powershell
python -m app.scripts.bootstrap_organization `
  --organization-name "HireFlow" `
  --public-slug "hireflow-careers" `
  --admin-name "HireFlow Admin" `
  --admin-email "admin@example.com"
```

The frontend defaults to `VITE_PUBLIC_ORGANIZATION_SLUG=hireflow-careers`, matching the bootstrap command above. Set the variable in Vercel only if you use a different organization, then redeploy so the override is included in the frontend build. The admin can sign in after the organization bootstrap. Vercel Daemons currently run only for production deployments, so resume parsing will not run in Preview deployments. For the app's 10 MiB resume upload limit, Vercel's 20 MiB request body beta requires `VERCEL_SUPPORT_LARGE_REQUEST_BODY=1` and the Performance 4 GB function setting (Pro/Enterprise); without that opt-in, reduce the app upload limit or use direct-to-object-storage uploads.

This repository can prepare the deployment, but it cannot create the Vercel project, provision external services, set account-level environment variables, or deploy without access to your Vercel account and provider credentials.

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
