# HireFlow API

FastAPI backend for the HireFlow ATS. The React frontend lives in the repository root and uses these APIs for authentication, jobs, candidates, applications, pipeline, interviews, in-app notifications, organization settings, resume upload/parsing, and public careers.

## Development

1. Copy `.env.example` to `.env`.
2. Start PostgreSQL.
3. Install dependencies: `pip install -e .` and `pip install pytest` for tests.
4. Run migrations: `alembic upgrade head`.
5. Start the API: `uvicorn app.main:app --reload`.

## Tests

`pytest`

## Job management API

All private job endpoints require a bearer access token and an assigned organization. Recruiters and organization admins can manage jobs; other roles receive `403`. A job ID from another organization is returned as `404` to avoid exposing its existence.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/jobs` | Create a job in the caller's organization |
| `GET` | `/api/v1/jobs` | Paginated organization job search |
| `GET` | `/api/v1/jobs/{job_id}` | Get a tenant-scoped job and its skills |
| `PATCH` | `/api/v1/jobs/{job_id}` | Partially update job fields and skills |
| `DELETE` | `/api/v1/jobs/{job_id}` | Soft-close a job; retains its record |
| `GET` | `/api/v1/public/jobs` | Paginated list of open careers jobs |
| `GET` | `/api/v1/public/jobs/{job_id}` | Get an open careers job |
| `GET` | `/api/v1/public/organizations/{public_slug}/jobs` | Paginated list of open jobs for one organization |
| `GET` | `/api/v1/public/organizations/{public_slug}/jobs/{job_id}` | Get an open job scoped to one organization |

`GET /jobs` supports `page` (default 1), `page_size` (default 20, maximum 100), `search`, `status`, `location`, and `employment_type`. Public listing supports the same filters except `status`; it always returns open jobs. List responses use `{items, total, page, page_size, pages}`.

Create/update payloads accept `title`, `description`, `department`, `location`, `employment_type` (`full-time`, `part-time`, `contract`, `internship`), `experience_min/max`, `salary_min/max`, `salary_currency`, `required_skills`, `preferred_skills`, and `status` (`draft`, `open`, `paused`, `closed`). Experience and salary ranges are validated. Skills are normalized into shared `skills` rows and associated through `job_skills`.

Job response IDs are UUID strings. `applicants_count` is computed from application records; the frontend uses these UUIDs and the API response count directly.

## Candidate management API

Private candidate endpoints require a bearer access token. Organization admins and recruiters can manage profiles, notes, and tags in their organization. Candidate-role users can view and update only profiles linked to their global account, including their profiles across organizations; they cannot change profile email or delete a profile. Interviewers are denied until an assignment relationship can scope access. Other candidates' IDs and soft-deleted profiles return `404`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/candidates` | Create a tenant candidate profile, or the authenticated candidate's own profile |
| `GET` | `/api/v1/candidates` | Search, filter, sort, and paginate candidate summaries |
| `GET` | `/api/v1/candidates/{candidate_id}` | Get a candidate profile and structured education, experience, projects, certifications, and tags |
| `PATCH` | `/api/v1/candidates/{candidate_id}` | Update profile fields; supplied nested arrays replace that section |
| `DELETE` | `/api/v1/candidates/{candidate_id}` | Soft-delete a candidate profile (admin/recruiter only) |
| `GET` | `/api/v1/candidates/{candidate_id}/notes` | Paginated notes list (admin/recruiter only) |
| `POST` | `/api/v1/candidates/{candidate_id}/notes` | Add a recruiter note |
| `PATCH` | `/api/v1/candidates/{candidate_id}/notes/{note_id}` | Edit a note as its author or an organization admin |
| `DELETE` | `/api/v1/candidates/{candidate_id}/notes/{note_id}` | Soft-delete a note as its author or an organization admin |
| `POST` | `/api/v1/candidates/{candidate_id}/tags` | Add an idempotent, case-normalized tag |
| `DELETE` | `/api/v1/candidates/{candidate_id}/tags/{tag_id}` | Remove a candidate tag |
| `POST` | `/api/v1/candidates/{candidate_id}/link-account` | Admin/Recruiter: staff-verify and link an unlinked profile |

`GET /candidates` accepts `page` (default 1), `page_size` (default 20, maximum 100), `search` (name/email), `skill`, `location`, `min_experience`, `max_experience`, `education`, `sort_by` (`created_at`, `updated_at`, `name`, `email`, `location`, `experience_years`), and `sort_order` (`asc`/`desc`). List responses use `{items, total, page, page_size, pages}`. Experience years can be supplied directly; when omitted, they are estimated from non-overlapping dated experience entries.

Candidate creation accepts `name`, `email`, `phone`, `location`, `professional_summary`, `portfolio_url`, `linkedin_url`, `github_url`, `notice_period_days`, `experience_years`, and nested `skills`, `education`, `experience`, `projects`, and `certifications` arrays. Education records support grade; experience records support technologies. Email is unique per organization (case-normalized). Candidate skills reuse the shared `skills` catalog. Notes are private to the organization; tags are normalized for duplicate detection.

## Candidate onboarding and public careers portals

Candidate accounts are global identities (`users.organization_id` is not used to select an employer). A candidate can have at most one Candidate profile per organization. Public organization slugs resolve server-side to the tenant; clients must not send an organization ID to choose a tenant.

| Method | Path | Permissions | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/public/organizations/{public_slug}/candidate-registration` | Public | Create a Candidate account and profile in the selected organization |
| `POST` | `/api/v1/public/organizations/{public_slug}/candidate-profile` | Candidate | Add the authenticated candidate's profile in another organization |
| `POST` | `/api/v1/candidates/{candidate_id}/link-account` | Admin/Recruiter in profile organization | Staff-verify and link an existing unlinked profile |
| `GET` | `/api/v1/public/organizations/{public_slug}/jobs` | Public | Browse only that organization's open jobs |
| `GET` | `/api/v1/public/organizations/{public_slug}/jobs/{job_id}` | Public | Read an open job only if it belongs to that organization |

Portal registration accepts `full_name`, `email`, `password`, and the same optional profile fields and nested skills/education/experience/projects/certifications as Candidate creation. It returns an access token, refresh token, user, candidate profile, and `profile_link_pending`. If an existing unlinked recruiter-created profile has the same email, registration creates the global account but does **not** link it; `candidate` is `null`, `profile_link_pending` is `true`, and a same-organization Admin/Recruiter must verify and link it. Existing accounts must sign in and use the authenticated profile endpoint for another organization. A profile with a matching email that is not linked is never auto-linked.

Registration returns `201` with the existing auth token fields plus `candidate` (`CandidateDetail` or `null`) and `profile_link_pending`. Duplicate accounts return `409`; an unknown public slug returns `404`. The authenticated profile endpoint returns `CandidateDetail` with `201`; duplicate or staff-review-required profiles return `409`, while missing authentication returns `401` and non-Candidate roles return `403`. Organization-scoped public job lookups return `404` for unknown organizations and jobs outside the selected organization.

Example portal registration:

```http
POST /api/v1/public/organizations/acme-careers/candidate-registration
Content-Type: application/json
```

```json
{
  "full_name": "Avery Parker",
  "email": "avery@example.com",
  "password": "StrongPass123!",
  "location": "Pune",
  "skills": [{"name": "Python"}]
}
```

Recruiter/Admin account linking takes the candidate account email and requires an active Candidate account with an exact case-insensitive match to the profile email. The organization is derived from the caller's authenticated tenant and the profile; successful links store the actor and timestamp. For example:

```http
POST /api/v1/candidates/{candidate_id}/link-account
Authorization: Bearer <recruiter-or-admin-access-token>
Content-Type: application/json
```

```json
{"email": "avery@example.com"}
```

Account linking returns the linked `CandidateDetail`; mismatched emails or already-linked profiles return `409`, and profiles outside the caller's organization return `404`.

Email verification delivery is not currently implemented. A public slug is a locator, not a secret or authorization credential. Existing unlinked-profile association therefore depends on an Admin/Recruiter performing the staff verification step. Organization slugs for existing records are backfilled from their unique organization IDs; newly provisioned organizations receive stable generated slugs.

Response IDs are UUID strings. Application-specific properties (`role`, `jobId`, `stage`, `score`, `missing`, and `source`) remain `null` on Candidate responses because those values belong to individual applications; the frontend combines candidate profiles with their application responses where needed.

## Application management API

Applications connect an existing Candidate profile to an existing Job. No organization ID is accepted from a request body. Jobs must be open for new applications. Candidate submission requires a Candidate profile linked to the account in that job's organization; tenant selection is derived from the job and profile, not `User.organization_id`. The `/public/jobs/.../applications` route is public-job flow, but submission is authenticated as the Candidate role.

| Method | Path | Permissions | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/public/jobs/{job_id}/applications` | Candidate; linked profile in the job tenant | Apply to an open public job |
| `POST` | `/api/v1/applications` | Admin/Recruiter; same-tenant Job and Candidate | Create an application on a candidate's behalf |
| `GET` | `/api/v1/applications` | Admin/Recruiter: tenant-wide; Candidate: own across organizations | Search/filter/sort/paginate applications |
| `GET` | `/api/v1/applications/{application_id}` | Admin/Recruiter: tenant; Candidate: own only | Read application details |
| `POST` | `/api/v1/applications/{application_id}/withdraw` | Candidate: own active application | Withdraw an application |
| `GET` | `/api/v1/jobs/{job_id}/applications` | Admin/Recruiter in the job tenant | List a job's applications |
| `GET` | `/api/v1/candidates/{candidate_id}/applications` | Admin/Recruiter in the tenant; Candidate: own profile | List a candidate's applications |

Interviewers and unauthenticated callers cannot access or submit applications through these endpoints. Cross-tenant or inaccessible IDs return `404`; duplicate applications return `409`. Status begins as `applied`; withdrawal changes it to `withdrawn`. A candidate may apply only once per job, including after withdrawing. Hiring Pipeline endpoints below manage the remaining application stages. `applicants_count` in Job responses is calculated from application records and counts every non-withdrawn application regardless of current stage.

### Request and response examples

Candidate submission (bearer token required; source is set to `careers` by the API):

```http
POST /api/v1/public/jobs/3ee58ab2-12c0-4c1b-86a6-42756db4be42/applications
Authorization: Bearer <candidate-access-token>
Content-Type: application/json
```

```json
{"cover_letter": "I am excited to contribute to the team."}
```

Recruiter/Admin submission:

```http
POST /api/v1/applications
Authorization: Bearer <recruiter-or-admin-access-token>
Content-Type: application/json
```

```json
{
  "job_id": "3ee58ab2-12c0-4c1b-86a6-42756db4be42",
  "candidate_id": "b457451e-ab91-4a2d-b717-26974034c544",
  "source": "referral",
  "cover_letter": "Referred by the engineering team."
}
```

Application responses contain application/job/candidate IDs, job title, candidate name/email, status, source, cover letter, applied/withdrawal timestamps, and created/updated timestamps. Example:

```json
{
  "id": "a9d8fa87-25ba-4ec5-9fb0-c0a33cb61786",
  "job_id": "3ee58ab2-12c0-4c1b-86a6-42756db4be42",
  "job_title": "Platform Engineer",
  "candidate_id": "b457451e-ab91-4a2d-b717-26974034c544",
  "candidate_name": "Taylor Candidate",
  "candidate_email": "taylor@example.com",
  "status": "applied",
  "applied_at": "2026-12-04T10:00:00Z",
  "cover_letter": "I am excited to contribute to the team.",
  "source": "careers",
  "withdrawn_at": null,
  "created_at": "2026-12-04T10:00:00Z",
  "updated_at": "2026-12-04T10:00:00Z"
}
```

`GET /applications` supports `page`, `page_size` (maximum 100), `search` (candidate name/email or job title), `job_id`, `candidate_id`, `status` (`applied`, `screening`, `interview`, `offer`, `hired`, `rejected`, or `withdrawn`), `source` (`careers`/`recruiter`/`referral`/`other`), `sort_by` (`applied_at`, `created_at`, `updated_at`, `candidate_name`, `job_title`, `status`), and `sort_order` (`asc`/`desc`). Responses use the shared `{items, total, page, page_size, pages}` envelope.

## Hiring pipeline API

The existing `applications.status` column is the single source of truth for current stage. The status values are `applied`, `screening`, `interview`, `offer`, `hired`, `rejected`, and `withdrawn`; there is no duplicate pipeline state. Application creation records the initial `applied` history event. The existing candidate-only withdrawal endpoint records a `withdrawn` event and retains its current rule: withdrawal is accepted only from `applied`.

| Method | Path | Permissions | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/pipeline/applications` | Admin/Recruiter: tenant; Candidate: own applications; Interviewer: assigned applications | Filtered, sorted, paginated pipeline listing |
| `GET` | `/api/v1/pipeline/applications/{application_id}` | Same scoped read roles | Read application details and current stage |
| `PATCH` | `/api/v1/pipeline/applications/{application_id}/stage` | Admin/Recruiter in application tenant | Move to a valid next stage |
| `GET` | `/api/v1/pipeline/applications/{application_id}/history` | Scoped read roles | Paginated stage transition history |
| `GET` | `/api/v1/pipeline/applications/{application_id}/notes` | Admin/Recruiter in application tenant | Paginated internal recruiter notes |
| `POST` | `/api/v1/pipeline/applications/{application_id}/notes` | Admin/Recruiter in application tenant | Add an internal note |
| `GET` | `/api/v1/pipeline/applications/{application_id}/interviewers` | Admin/Recruiter in application tenant | List Interviewers explicitly authorized to read the application |
| `POST` | `/api/v1/pipeline/applications/{application_id}/interviewers/{user_id}` | Admin/Recruiter in application tenant | Grant a same-organization active Interviewer read access |
| `DELETE` | `/api/v1/pipeline/applications/{application_id}/interviewers/{user_id}` | Admin/Recruiter in application tenant | Revoke that read access |
| `GET` | `/api/v1/pipeline/counts` | Admin/Recruiter in organization | Return counts for each current stage |

Pipeline listing accepts `page` (default 1), `page_size` (default 20, maximum 100), `job_id`, `stage`, inclusive `applied_from` and `applied_to` dates, `sort_by` (`applied_at`, `updated_at`, `status`, `candidate_name`, `job_title`), and `sort_order` (`asc`/`desc`). History accepts `page` and `page_size` (default 50, maximum 100). Counts accept optional `job_id` and the same applied-date bounds; every stage is returned, including zero counts and `withdrawn`. Cross-tenant application IDs and applications not assigned to an Interviewer return `404`.

Stage transitions are forward-only: `applied → screening → interview → offer → hired`; any of `applied`, `screening`, `interview`, or `offer` may instead move to `rejected`. No skipping, backward transition, or transition out of `hired`, `rejected`, or `withdrawn` is allowed. Rejection requires a reason. Other transitions can include an optional reason. Attempting an invalid or repeated transition returns `409`; malformed requests and missing rejection reasons return `422`. The stage endpoint cannot set `withdrawn`; candidates use the existing withdrawal endpoint. A withdrawn application cannot re-enter the pipeline.

Transition request example:

```http
PATCH /api/v1/pipeline/applications/a9d8fa87-25ba-4ec5-9fb0-c0a33cb61786/stage
Authorization: Bearer <recruiter-access-token>
Content-Type: application/json
```

```json
{"stage": "rejected", "reason": "Required experience was not demonstrated."}
```

Every transition records the previous and new stage, acting user, timestamp, and optional reason. Legacy applications are backfilled with their initial Applied event; withdrawn legacy records also receive a Withdrawn event. Because the prior implementation did not record the actor for withdrawals, the actor is unknown (null) for those backfilled withdrawal events. Candidate and Interviewer history responses omit internal reasons and actor IDs. Candidate history is limited to the candidate’s own application; internal notes and rejection reasons are visible only to Admin/Recruiter. Interviewers have read-only access only after an Admin/Recruiter explicitly assigns them; scheduling an interview also creates the assignment used to scope interviewer access.

Job `applicants_count` now counts all non-withdrawn applications, independent of stage. Pipeline dashboard counts group applications by their current `status`; withdrawn records are included in the stage breakdown but excluded from Job applicant counts.

Migration revision `20261205_007` follows `20261205_006`. It extends the existing PostgreSQL application status enum, adjusts the withdrawal timestamp constraint, creates stage history, internal notes, and interviewer assignment tables, adds tenant-aware constraints/indexes, and backfills existing history. Downgrade maps active pipeline statuses back to `applied` and drops pipeline records; this is intentionally lossy and should not be used as a routine rollback after pipeline activity.

## Job applicant matching API

`GET /api/v1/jobs/{job_id}/matches` ranks non-withdrawn applicants for a job. Admins and Recruiters can use it only within their authenticated organization. A job from another organization returns `404`; Candidates and Interviewers receive `403`.

The current baseline is deterministic and explainable, not a trained or semantic model. It scores required skills (60 weight), preferred skills (10), experience fit (20), and location fit (10), then normalizes over the criteria configured for the job. Skill aliases currently include JS/JavaScript, ReactJS/React, and Postgres/PostgreSQL. Candidate skills combine the canonical profile, experience technologies, and the latest attempt for the active resume only when that attempt completed successfully. The response includes matched/missing skills, factor details, reasons, and the method version. Missing profile data receives no credit for that factor. Scores are not calibrated hiring recommendations and have not been evaluated against recruiter labels.

Query parameters include `page`, `page_size` (maximum 100), `minimum_score`, `maximum_score`, `stage`, `skill`, `location`, `min_experience`, `max_experience`, `max_notice_period_days`, and `education`. A filter range with its minimum above its maximum returns `422`.

```http
GET /api/v1/jobs/3ee58ab2-12c0-4c1b-86a6-42756db4be42/matches?minimum_score=70&skill=Python
Authorization: Bearer <recruiter-access-token>
```

The response uses the standard paginated envelope; each result contains `candidate_id`, `candidate_name`, `application_id`, `application_status`, `score` (0–100), `score_method`, `reasons`, and a `breakdown`.

## Interview scheduling API

Interviews are organization-scoped records linked to an existing application. Scheduling requires an active Interviewer in the same organization and creates the application's interviewer assignment if needed. The API stores meeting details and feedback; it does not provision external calendar events, meeting rooms, or send email.

| Method | Path | Permissions | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/interviews` | Admin/Recruiter: organization; Interviewer: assigned interviews; Candidate: own applications | Filtered and paginated interview list |
| `POST` | `/api/v1/interviews` | Admin/Recruiter | Schedule an interview for an organization application |
| `GET` | `/api/v1/interviews/{interview_id}` | Same scoped read roles as list | Retrieve one visible interview |
| `PATCH` | `/api/v1/interviews/{interview_id}` | Admin/Recruiter | Reschedule or change status |
| `GET` | `/api/v1/interviews/{interview_id}/feedback` | Admin/Recruiter; assigned Interviewer | Read private interview feedback |
| `POST` | `/api/v1/interviews/{interview_id}/feedback` | Admin/Recruiter; assigned Interviewer | Create or update the caller's feedback |

Interview listing accepts `page` (default 1), `page_size` (default 25, maximum 100), `status` (`scheduled`, `completed`, `cancelled`), `starts_after`, `starts_before`, and `sort_order`. Candidate users can see only interviews for their linked profiles; Interviewers can see only interviews assigned to them. Candidates cannot read or write internal feedback. Only Admin/Recruiters can schedule, reschedule, or change interview status.

Create request example:

```http
POST /api/v1/interviews
Authorization: Bearer <recruiter-access-token>
Content-Type: application/json
```

```json
{
  "application_id": "a9d8fa87-25ba-4ec5-9fb0-c0a33cb61786",
  "interviewer_user_id": "74a2c83f-3f65-4936-bab9-222c4907742b",
  "title": "Technical interview",
  "interview_type": "video",
  "scheduled_start": "2026-12-10T09:00:00Z",
  "scheduled_end": "2026-12-10T10:00:00Z",
  "timezone": "UTC",
  "meeting_url": "https://meet.example.com/room",
  "location": null
}
```

`interview_type` is `video`, `onsite`, `phone`, or `other`. Video interviews require an HTTP(S) meeting URL; onsite interviews require a location. End time must be after start time and request datetimes must include a timezone. Withdrawn or rejected applications cannot receive a new interview. Status may be changed from `scheduled` to `completed` or `cancelled`; terminal interviews cannot be edited again. Feedback ratings are from 1 to 5; a user submitting again updates that user's existing feedback rather than creating duplicate entries.

The interview response includes its ID, application/job/candidate identifiers and names, interviewer identifier and name, title/type/status, scheduled times/timezone, meeting URL/location, creator, and timestamps. A candidate receives only their own interview details; feedback and recruiter notes are never included in the candidate response.

Migration revision `20261208_009` follows `20261205_008`. It creates the tenant-linked interview and feedback tables, PostgreSQL interview enums, application/interviewer foreign keys, schedule indexes, and time/rating check constraints. Downgrade drops interview and feedback records.

## Organization settings API

| Method | Path | Permissions | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/organization` | Admin/Recruiter in the organization | Read organization profile |
| `PATCH` | `/api/v1/organization` | Admin only | Update organization name, website, industry, size, or address |
| `GET` | `/api/v1/organization/users` | Admin/Recruiter in the organization | Read organization Admin, Recruiter, and Interviewer roster |

Organization IDs are derived from the authenticated account and are never accepted as tenant selectors. The user-list endpoint is read-only and excludes Candidate accounts; invitations and role changes are not exposed. The public careers slug is read-only.

```http
PATCH /api/v1/organization
Authorization: Bearer <admin-access-token>
Content-Type: application/json
```

```json
{"name": "HireFlow Careers", "website": "https://hireflow.example", "industry": "Technology"}
```

## In-app notifications API

Notifications are persisted for an individual recipient and scoped to their organization. Application submission, withdrawal, and stage changes create application notifications; interview scheduling/status changes and first feedback submission create interview notifications. Delivery is in-app only; no email, push, or external notification service is configured.

| Method | Path | Permissions | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/notifications` | Any authenticated user | List only the caller's notifications |
| `PATCH` | `/api/v1/notifications/{notification_id}/read` | Notification recipient | Mark one notification as read |
| `POST` | `/api/v1/notifications/read-all` | Any authenticated user | Mark all caller notifications as read |

The list accepts `page`, `page_size` (maximum 100), and `unread_only`; it returns `{items, total, page, page_size, pages}`. Each item contains its type, title, message, optional application/interview ID, read timestamp, and creation timestamp. A notification ID belonging to another user returns `404`.

Migration revision `20261208_010` follows `20261208_009`. It adds recipient-scoped notifications with tenant-aware application/interview foreign keys and indexes for recipient history and unread filtering. Downgrade drops notification records.

Example list request and paginated response:

```http
GET /api/v1/applications?status=applied&source=referral&page=1&page_size=20&sort_by=applied_at&sort_order=desc
Authorization: Bearer <recruiter-access-token>
```

```json
{
  "items": [
    {
      "id": "a9d8fa87-25ba-4ec5-9fb0-c0a33cb61786",
      "job_id": "3ee58ab2-12c0-4c1b-86a6-42756db4be42",
      "job_title": "Platform Engineer",
      "candidate_id": "b457451e-ab91-4a2d-b717-26974034c544",
      "candidate_name": "Taylor Candidate",
      "candidate_email": "taylor@example.com",
      "status": "applied",
      "applied_at": "2026-12-04T10:00:00Z",
      "cover_letter": "Referred by the engineering team.",
      "source": "referral",
      "withdrawn_at": null,
      "created_at": "2026-12-04T10:00:00Z",
      "updated_at": "2026-12-04T10:00:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20,
  "pages": 1
}
```

Migration revision `20261204_004` follows candidate revision `20261204_003`. It adds a composite Job tenant key and the application table, with tenant-aware foreign keys and a uniqueness constraint for one application per job/candidate. Onboarding migration `20261205_005` follows `20261204_004`; it adds/backfills unique public organization slugs, changes candidate-account uniqueness to `(organization_id, user_id)`, and records account-link actor/time. Earlier migration files remain unchanged.

## Resume management API

Resume metadata is stored in PostgreSQL; document bytes are stored through a private storage adapter and are never stored in the database. Candidate users can manage resumes only for their own linked candidate profile. Admins and Recruiters can upload, list, inspect, download, and preview resumes for candidates in their organization; only the candidate can activate or delete a resume version. Interviewers and unauthenticated callers are denied. Cross-tenant and non-owned resume IDs return `404`.

| Method | Path | Permissions | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/candidates/{candidate_id}/resumes` | Candidate: own profile; Admin/Recruiter: same organization | Upload a PDF or DOCX as a new version |
| `POST` | `/api/v1/candidates/{candidate_id}/resumes/bulk` | Candidate: own profile; Admin/Recruiter: same organization | Upload 2–10 resume versions with per-file results |
| `GET` | `/api/v1/candidates/{candidate_id}/resumes` | Candidate: own profile; Admin/Recruiter: same organization | List versions with pagination and sorting |
| `GET` | `/api/v1/resumes/{resume_id}` | Candidate: owner; Admin/Recruiter: same organization | Read metadata |
| `GET` | `/api/v1/resumes/{resume_id}/download` | Candidate: owner; Admin/Recruiter: same organization | Privately stream the original document |
| `GET` | `/api/v1/resumes/{resume_id}/preview` | Candidate: owner; Admin/Recruiter: same organization | Privately stream a PDF inline |
| `POST` | `/api/v1/resumes/{resume_id}/activate` | Owning Candidate only | Select an available version as active |
| `DELETE` | `/api/v1/resumes/{resume_id}` | Owning Candidate only | Soft-delete metadata and remove its stored object |

Upload uses `multipart/form-data` with a `file` field and returns `201`. Maximum file size defaults to 10 MiB. Validation checks the PDF signature or the DOCX ZIP structure and OOXML document content, not only the filename or client-provided MIME type. Unsupported, malformed, mismatched, empty, or unsafe filenames return `422`; oversized content returns `413`. DOCX inline preview returns `415`; use the download endpoint instead.

Batch upload uses repeated `files` fields and accepts 2–10 files for one existing candidate. The aggregate request is bounded to ten times the configured per-file maximum plus multipart overhead. It returns per-file success/error details so one invalid file does not discard successful uploads. This uploads resume versions to a known candidate; it does not create candidate profiles or perform bulk candidate intake.

The list endpoint supports `page` (default 1), `page_size` (default 20, maximum 100), `sort_by` (`uploaded_at`, `version_number`, `original_filename`), and `sort_order` (`asc`/`desc`). Responses use the shared `{items, total, page, page_size, pages}` envelope. Resume metadata includes `id`, `candidate_id`, `uploaded_by_id`, `original_filename`, `file_type`, `file_size_bytes`, `version_number`, `upload_status`, `processing_status`, `is_active`, `uploaded_at`, `created_at`, and `updated_at`. Internal storage keys, object URLs, and credentials are never returned.

Upload statuses include `uploading`, `available`, `failed`, `delete_pending`, and `deleted`. Processing statuses are `not_started`, `queued`, `processing`, `completed`, and `failed`. A failed storage deletion leaves the resume inaccessible with `delete_pending`; repeating the same DELETE retries object cleanup.

### AI-assisted resume parsing

Parsing runs asynchronously through Celery and the existing Redis service. The original document remains in private storage; extracted text is held only during processing. Validated structured results and attempt metadata are stored separately from the canonical candidate profile. Parsing never updates a candidate profile unless a user explicitly approves selected fields.

| Method | Path | Permissions | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/resumes/{resume_id}/parsing` | Candidate: own resume; Admin/Recruiter: same organization | Queue parsing; returns the active attempt for duplicate requests |
| `GET` | `/api/v1/resumes/{resume_id}/parsing` | Same as above | Read current processing status and latest attempt metadata |
| `GET` | `/api/v1/resumes/{resume_id}/parsing/result` | Same as above | Retrieve validated suggestions after completion |
| `POST` | `/api/v1/resumes/{resume_id}/parsing/retry` | Same as above | Start a new attempt after failure; duplicate retries are idempotent |
| `POST` | `/api/v1/resumes/{resume_id}/parsing/approve` | Same as above | Apply selected parsed fields and record reviewer/field audit |

Interviewers and unauthenticated callers are denied; cross-tenant and non-owned resume IDs return `404`. The parsing trigger and retry return `202 Accepted`. The status response includes `resume_id`, `status`, and nullable `latest_attempt`. Result responses include the attempt metadata plus `extracted_data` containing personal information, categorized skills, education, experience, projects, certifications, and warnings.

Example approval request (only selected fields are applied):

```json
{
  "fields": ["skills", "education", "certifications"]
}
```

The trigger returns an attempt like:

```json
{
  "id": "parse-attempt-uuid",
  "resume_id": "resume-uuid",
  "attempt_number": 1,
  "status": "queued",
  "parser_version": "deterministic-v1",
  "queued_at": "2026-12-05T10:00:00Z",
  "started_at": null,
  "completed_at": null,
  "error_code": null
}
```

`GET .../result` returns that attempt metadata plus `extracted_data`, shaped like:

```json
{
  "personal": {
    "full_name": "Avery Candidate",
    "email": "avery@example.com",
    "phone": null,
    "location": null,
    "linkedin_url": null,
    "github_url": null,
    "portfolio_url": null
  },
  "skills": {
    "technical_skills": [],
    "programming_languages": ["Python"],
    "frameworks": [],
    "databases": [],
    "cloud_devops_tools": []
  },
  "education": [],
  "experience": [],
  "projects": [],
  "certifications": [],
  "warnings": []
}
```

Selected scalar fields replace their corresponding scalar values. Selected list fields append normalized non-duplicates and do not clear existing profile entries. Incomplete education/experience/project suggestions are not imported when required canonical fields are missing. A linked candidate account cannot have its email changed to a conflicting address. Candidate profile edits made through the existing `PATCH /candidates/{candidate_id}` endpoint retain their existing replace-the-supplied-array behavior.

The default parser is deterministic and local; it extracts verifiable contact fields, URLs, and known skills from the shared skill catalog. PDF and DOCX text extraction is bounded (100 PDF pages and 150,000 extracted characters); OCR is not included, so textless/scanned PDFs complete with a `no_text_extracted` warning. Malformed, encrypted, oversized-text, or unsupported files fail with a safe error code. Provider output is validated with Pydantic; malformed LLM output falls back to local extraction and is surfaced in `warnings`.

#### Parser configuration and privacy

`REDIS_URL` configures the Celery broker. The Compose setup starts Redis and a `resume-worker` alongside the API; for a local worker, run:

```powershell
celery -A app.worker.celery_app:celery_app worker --loglevel=INFO --pool=solo
```

The backend requires the Python Redis client version `6.1` or newer (below `7`) for the installed Celery transport. If the broker cannot be reached or the client is incompatible, parsing requests return `503` and the attempt is recorded as failed rather than left queued.

To opt into an OpenAI-compatible structured JSON provider, set `RESUME_PARSER_PROVIDER=openai_compatible` plus `RESUME_PARSER_BASE_URL`, `RESUME_PARSER_MODEL`, and `RESUME_PARSER_API_KEY`. The default `RESUME_PARSER_PROVIDER=deterministic` makes no external provider calls. If the optional provider is enabled, resume text (including personal information) is sent to the configured endpoint; configure it only after confirming the organization’s consent, data-retention, and vendor requirements. API keys are read from environment settings and are never returned or logged. `RESUME_PARSER_TIMEOUT_SECONDS` bounds provider requests.

Migration revision `20261205_008` follows `20261205_007`. It adds tenant-scoped parse attempts and review audit, plus canonical candidate certifications and the grade/technology fields needed to accept parsed profile data. The migration reuses the existing resume processing lifecycle and does not alter previous revisions. The current Alembic head is `20261208_010`, which adds interview scheduling at `20261208_009` and recipient-scoped in-app notifications at `20261208_010`.

### Storage configuration and local development

`RESUME_STORAGE_BACKEND=local` is the default. Local objects are kept under the private `RESUME_LOCAL_STORAGE_PATH` (default `./var/resumes`); Docker Compose mounts this path to a persistent `hireflow_resumes` volume. The local adapter uses opaque generated keys and atomic file replacement. For S3-compatible storage, set `RESUME_STORAGE_BACKEND=s3`, `RESUME_S3_BUCKET`, and `RESUME_S3_REGION`; optionally set `RESUME_S3_ENDPOINT_URL` and `RESUME_S3_PREFIX`. The S3 adapter uses the standard boto3 credential chain and private bucket access; configure credentials and bucket policy in the runtime environment, not in source control. `RESUME_MAX_UPLOAD_BYTES` controls the configured maximum.

Example upload:

```http
POST /api/v1/candidates/b457451e-ab91-4a2d-b717-26974034c544/resumes
Authorization: Bearer <candidate-or-authorized-staff-access-token>
Content-Type: multipart/form-data
```

Attach the resume file in the multipart `file` field. A successful response resembles:

```json
{
  "id": "a9d8fa87-25ba-4ec5-9fb0-c0a33cb61786",
  "candidate_id": "b457451e-ab91-4a2d-b717-26974034c544",
  "uploaded_by_id": "8b5aaf42-5112-40e9-a4bf-9b143bcab312",
  "original_filename": "avery-resume.pdf",
  "file_type": "pdf",
  "file_size_bytes": 204800,
  "version_number": 1,
  "upload_status": "available",
  "processing_status": "not_started",
  "is_active": true,
  "uploaded_at": "2026-12-05T10:00:00Z",
  "created_at": "2026-12-05T10:00:00Z",
  "updated_at": "2026-12-05T10:00:00Z"
}
```

Migration revision `20261205_006` follows `20261205_005`. It creates tenant-scoped resume metadata, status enums, foreign keys, candidate-version uniqueness, and a partial unique index allowing at most one active, non-deleted version per candidate. Generate offline SQL with `alembic upgrade head --sql`; applying this migration against live PostgreSQL is a separate deployment step.
