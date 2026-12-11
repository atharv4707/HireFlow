export type Stage = 'Applied' | 'Screening' | 'Interview' | 'Offer' | 'Hired' | 'Rejected'
export const PIPELINE_STAGES: Stage[] = ['Applied', 'Screening', 'Interview', 'Offer', 'Hired', 'Rejected']

export type UserRole = 'admin' | 'recruiter' | 'interviewer' | 'candidate'

export interface AuthUser {
  id: string
  full_name: string
  email: string
  role: UserRole
}

export interface AuthResponse {
  access_token: string
  refresh_token: string
  token_type: 'bearer'
  user: AuthUser
  candidate?: CandidateDetail | null
  profile_link_pending?: boolean
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  pages: number
}

export type ApiJobStatus = 'draft' | 'open' | 'paused' | 'closed'
export type ApiEmploymentType = 'full-time' | 'part-time' | 'contract' | 'internship'
export type ApiApplicationStatus =
  | 'applied'
  | 'screening'
  | 'interview'
  | 'offer'
  | 'hired'
  | 'rejected'
  | 'withdrawn'

export interface ApiJob {
  id: string
  title: string
  department: string | null
  location: string
  employment_type: ApiEmploymentType
  experience_min: number | string | null
  experience_max: number | string | null
  salary_min: number | string | null
  salary_max: number | string | null
  salary_currency: string
  status: ApiJobStatus
  applicants_count: number
  created_at: string
  updated_at: string
}

export interface ApiJobDetail extends ApiJob {
  description: string
  required_skills: string[]
  preferred_skills: string[]
}

export interface CandidateSummary {
  id: string
  name: string
  initials: string
  role: string | null
  jobId: string | null
  location: string | null
  experience: string | null
  experience_years: number | string | null
  stage: string | null
  score: number | null
  email: string
  phone: string | null
  skills: string[]
  missing: string[] | null
  education: string | null
  source: string | null
  created_at: string
  updated_at: string
}

export interface CandidateDetail extends CandidateSummary {
  professional_summary: string | null
  portfolio_url: string | null
  linkedin_url: string | null
  github_url: string | null
  notice_period_days: number | null
  education_records: Array<{
    id: string
    institution: string
    degree: string | null
    field_of_study: string | null
    grade: string | null
    start_date: string | null
    end_date: string | null
    description: string | null
  }>
  experience_records: Array<{
    id: string
    title: string
    company: string
    location: string | null
    employment_type: string | null
    start_date: string
    end_date: string | null
    is_current: boolean
    description: string | null
    technologies: string[]
  }>
  projects: Array<{
    id: string
    name: string
    description: string | null
    url: string | null
    technologies: string[]
  }>
  certifications: Array<{
    id: string
    name: string
    issuer: string | null
    issued_date: string | null
  }>
  tags: Array<{ id: string; name: string; created_at: string }>
}

export interface ApiApplication {
  id: string
  job_id: string
  job_title: string
  candidate_id: string
  candidate_name: string
  candidate_email: string
  status: ApiApplicationStatus
  applied_at: string
  cover_letter: string | null
  source: 'careers' | 'recruiter' | 'referral' | 'other'
  withdrawn_at: string | null
  created_at: string
  updated_at: string
}

export type ApiInterviewStatus = 'scheduled' | 'completed' | 'cancelled'
export type ApiInterviewType = 'video' | 'onsite' | 'phone' | 'other'

export interface ApiInterview {
  id: string
  application_id: string
  job_title: string
  candidate_id: string
  candidate_name: string
  interviewer_user_id: string
  interviewer_name: string
  title: string
  interview_type: ApiInterviewType
  status: ApiInterviewStatus
  scheduled_start: string
  scheduled_end: string
  timezone: string
  meeting_url: string | null
  location: string | null
  created_by_user_id: string
  created_at: string
  updated_at: string
}

export interface ApiInterviewFeedback {
  id: string
  interview_id: string
  submitted_by_user_id: string
  submitted_by_name: string
  rating: number
  content: string
  created_at: string
  updated_at: string
}

export interface InterviewWritePayload {
  application_id?: string
  interviewer_user_id?: string
  title: string
  interview_type: ApiInterviewType
  scheduled_start: string
  scheduled_end: string
  timezone: string
  meeting_url: string | null
  location: string | null
}

export interface OrganizationProfile {
  id: string
  name: string
  public_slug: string
  website: string | null
  industry: string | null
  size: string | null
  address: string | null
  created_at: string
}

export interface OrganizationUser {
  id: string
  full_name: string
  email: string
  role: UserRole
  status: 'active' | 'invited' | 'disabled'
  created_at: string
}

export type StaffRole = Extract<UserRole, 'admin' | 'recruiter' | 'interviewer'>

export interface ApiNotification {
  id: string
  notification_type: string
  title: string
  message: string
  application_id: string | null
  interview_id: string | null
  read_at: string | null
  created_at: string
}

export interface UiJob {
  id: string
  title: string
  location: string
  type: string
  experience: string
  salary: string
  status: 'Open' | 'Draft' | 'Paused' | 'Closed'
  applicants: number
  skills: string[]
}

export interface UiCandidate extends CandidateSummary {
  id: string
  role: string
  stage: Stage
  score: number | null
  applicationId?: string
}

export interface UiPipelineApplication extends UiCandidate {
  applicationId: string
  jobId: string
}

export function titleCase(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1)
}

export function toUiJob(job: ApiJob): UiJob {
  const experience =
    job.experience_min == null && job.experience_max == null
      ? 'Not specified'
      : `${job.experience_min ?? 0}–${job.experience_max ?? '+'} years`
  const salary =
    job.salary_min == null && job.salary_max == null
      ? 'Not specified'
      : `${job.salary_currency} ${job.salary_min ?? '—'}–${job.salary_max ?? '—'}`
  return {
    id: job.id,
    title: job.title,
    location: job.location,
    type: titleCase(job.employment_type),
    experience,
    salary,
    status: titleCase(job.status) as UiJob['status'],
    applicants: job.applicants_count,
    skills: [],
  }
}

export function toUiCandidate(
  candidate: CandidateSummary,
  application?: ApiApplication,
): UiCandidate {
  return {
    ...candidate,
    role: application?.job_title ?? candidate.role ?? 'Candidate profile',
    jobId: application?.job_id ?? candidate.jobId,
    stage: titleCase(application?.status ?? candidate.stage ?? 'applied') as Stage,
    score: candidate.score,
    source: application?.source ?? candidate.source,
    applicationId: application?.id,
  }
}

export function experienceLabel(value: number | string | null): string {
  if (value == null || value === '') return 'Experience not specified'
  const years = Number(value)
  return `${years} ${years === 1 ? 'year' : 'years'}`
}
