import { apiClient, apiErrorMessage } from './apiClient'
import { publicOrganizationSlug } from '../config'
import type {
  ApiApplication,
  ApiJob,
  ApiJobDetail,
  ApiApplicationStatus,
  ApiInterview,
  ApiInterviewFeedback,
  ApiInterviewStatus,
  ApiNotification,
  CandidateDetail,
  CandidateSummary,
  InterviewWritePayload,
  OrganizationProfile,
  OrganizationUser,
  PaginatedResponse,
  StaffRole,
  UiJob,
  UiPipelineApplication,
} from '../types/ats'
import {
  experienceLabel,
  titleCase,
  toUiCandidate,
  toUiJob,
} from '../types/ats'

export interface JobWritePayload {
  title: string
  description: string
  department: string | null
  location: string
  employment_type: 'full-time' | 'part-time' | 'contract' | 'internship'
  experience_min: number | null
  experience_max: number | null
  salary_min: number | null
  salary_max: number | null
  salary_currency: string
  required_skills: string[]
  preferred_skills: string[]
  status: 'draft' | 'open' | 'paused' | 'closed'
}

export interface CandidateNote {
  id: string
  candidate_id: string
  author_user_id: string
  content: string
  created_at: string
  updated_at: string
}

export interface CandidateTag {
  id: string
  name: string
  created_at: string
}

export interface JobCandidateMatch {
  candidate_id: string
  candidate_name: string
  application_id: string
  application_status: ApiApplicationStatus
  score: number
  score_method: string
  reasons: string[]
  breakdown: {
    required_skills_matched: string[]
    required_skills_missing: string[]
    preferred_skills_matched: string[]
    preferred_skills_missing: string[]
    experience_score: number | null
    candidate_experience_years: number | string | null
    location_score: number | null
    candidate_location: string | null
    used_completed_resume_parse: boolean
  }
}

export interface ResumeMetadata {
  id: string
  candidate_id: string
  uploaded_by_id: string
  original_filename: string
  file_type: 'pdf' | 'docx'
  file_size_bytes: number
  version_number: number
  upload_status: string
  processing_status: 'not_started' | 'queued' | 'processing' | 'completed' | 'failed'
  is_active: boolean
  uploaded_at: string
  created_at: string
  updated_at: string
}

export interface BulkResumeUploadResult {
  results: Array<{
    filename: string
    success: boolean
    resume: ResumeMetadata | null
    status_code: number | null
    error: string | null
  }>
  uploaded: number
  failed: number
}

export interface ResumeParseStatus {
  resume_id: string
  status: ResumeMetadata['processing_status']
  latest_attempt: {
    id: string
    resume_id: string
    attempt_number: number
    status: 'queued' | 'processing' | 'completed' | 'failed'
    parser_version: string
    queued_at: string
    started_at: string | null
    completed_at: string | null
    error_code: string | null
  } | null
}

interface ParsedEducation {
  institution: string | null
  degree: string | null
  field_of_study: string | null
  start_date: string | null
  end_date: string | null
  grade: string | null
}

interface ParsedExperience {
  company: string | null
  title: string | null
  start_date: string | null
  end_date: string | null
  is_current: boolean
  responsibilities: string[]
  technologies: string[]
}

interface ParsedProject {
  name: string | null
  description: string | null
  technologies: string[]
  url: string | null
}

interface ParsedCertification {
  name: string
  issuer: string | null
  issued_date: string | null
}

export interface ResumeParseResult extends NonNullable<ResumeParseStatus['latest_attempt']> {
  extracted_data: {
    personal: {
      full_name: string | null
      email: string | null
      phone: string | null
      location: string | null
      linkedin_url: string | null
      github_url: string | null
      portfolio_url: string | null
    }
    skills: {
      technical_skills: string[]
      programming_languages: string[]
      frameworks: string[]
      databases: string[]
      cloud_devops_tools: string[]
    }
    education: ParsedEducation[]
    experience: ParsedExperience[]
    projects: ParsedProject[]
    certifications: ParsedCertification[]
    warnings: string[]
  }
}

export interface PipelineCounts {
  total: number
  counts: Array<{ stage: ApiApplicationStatus; count: number }>
}

export interface CandidateDetailBundle extends CandidateDetail {
  applications: ApiApplication[]
}

export class ApplicationSubmittedResumeUploadError extends Error {
  readonly application: ApiApplication

  constructor(
    application: ApiApplication,
    uploadFailure: unknown,
  ) {
    super(`Your application was submitted, but the resume upload failed: ${apiErrorMessage(uploadFailure, 'upload failed')}`)
    this.name = 'ApplicationSubmittedResumeUploadError'
    this.application = application
  }
}

export type DashboardData = {
  jobs: UiJob[]
  applications: ApiApplication[]
  counts: PipelineCounts
  openJobsCount: number
}

function queryString(params: Record<string, string | number | boolean | undefined>) {
  return Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== undefined && value !== ''),
  )
}

function mapJobDetail(job: ApiJobDetail): UiJob & Pick<ApiJobDetail, 'description' | 'required_skills' | 'preferred_skills'> {
  return {
    ...toUiJob(job),
    skills: [...job.required_skills, ...job.preferred_skills],
    description: job.description,
    required_skills: job.required_skills,
    preferred_skills: job.preferred_skills,
  }
}

async function getAllApplications(params: Record<string, string | number | undefined> = {}) {
  const { data } = await apiClient.get<PaginatedResponse<ApiApplication>>('/applications', {
    params: queryString({ page: 1, page_size: 100, ...params }),
  })
  return data.items
}

async function getCandidateSummaries(params: Record<string, string | number | undefined> = {}) {
  const { data } = await apiClient.get<PaginatedResponse<CandidateSummary>>('/candidates', {
    params: queryString({ page: 1, page_size: 100, ...params }),
  })
  return data.items
}

function applicationsByCandidate(applications: ApiApplication[]) {
  return applications.reduce<Map<string, ApiApplication>>((latest, application) => {
    const current = latest.get(application.candidate_id)
    if (!current || application.applied_at > current.applied_at) {
      latest.set(application.candidate_id, application)
    }
    return latest
  }, new Map())
}

export const atsService = {
  async getDashboard(): Promise<DashboardData> {
    const [jobs, applications, pipeline, openJobsPage] = await Promise.all([
      this.getJobs(),
      getAllApplications(),
      apiClient.get<PipelineCounts>('/pipeline/counts').then(response => response.data),
      apiClient.get<PaginatedResponse<ApiJob>>('/jobs', { params: { page: 1, page_size: 1, status: 'open' } })
        .then(response => response.data),
    ])
    return {
      jobs,
      applications,
      counts: pipeline,
      openJobsCount: openJobsPage.total,
    }
  },

  async getJobs(params: { search?: string; status?: string; location?: string } = {}) {
    const { data } = await apiClient.get<PaginatedResponse<ApiJob>>('/jobs', {
      params: queryString({ page: 1, page_size: 100, ...params }),
    })
    return data.items.map(toUiJob)
  },

  async getJob(jobId: string): Promise<ApiJobDetail> {
    const { data } = await apiClient.get<ApiJobDetail>(`/jobs/${encodeURIComponent(jobId)}`)
    return data
  },

  async createJob(payload: JobWritePayload): Promise<ApiJobDetail> {
    const { data } = await apiClient.post<ApiJobDetail>('/jobs', payload)
    return data
  },

  async updateJob(jobId: string, payload: Partial<JobWritePayload>): Promise<ApiJobDetail> {
    const { data } = await apiClient.patch<ApiJobDetail>(
      `/jobs/${encodeURIComponent(jobId)}`,
      payload,
    )
    return data
  },

  async closeJob(jobId: string): Promise<ApiJobDetail> {
    const { data } = await apiClient.delete<ApiJobDetail>(`/jobs/${encodeURIComponent(jobId)}`)
    return data
  },

  async getCandidates(params: { search?: string; skill?: string; location?: string } = {}) {
    const [candidates, applications] = await Promise.all([
      getCandidateSummaries(params),
      getAllApplications(),
    ])
    const latestApplications = applicationsByCandidate(applications)
    return candidates.map(candidate =>
      toUiCandidate(candidate, latestApplications.get(candidate.id)),
    )
  },

  async getJobMatches(
    jobId: string,
    params: {
      minimum_score?: number
      stage?: ApiApplicationStatus
      skill?: string
      location?: string
      min_experience?: number
      max_experience?: number
      max_notice_period_days?: number
      education?: string
    } = {},
  ): Promise<JobCandidateMatch[]> {
    const { data } = await apiClient.get<PaginatedResponse<JobCandidateMatch>>(
      `/jobs/${encodeURIComponent(jobId)}/matches`,
      { params: queryString({ page: 1, page_size: 100, ...params }) },
    )
    return data.items
  },

  async getCandidate(candidateId: string): Promise<CandidateDetailBundle> {
    const [profile, applications] = await Promise.all([
      apiClient.get<CandidateDetail>(`/candidates/${encodeURIComponent(candidateId)}`),
      this.getCandidateApplications(candidateId),
    ])
    return { ...profile.data, applications }
  },

  async getMyCandidate(): Promise<CandidateDetailBundle | null> {
    const candidates = await getCandidateSummaries({ page_size: 10 })
    const candidate = candidates[0]
    return candidate ? atsService.getCandidate(candidate.id) : null
  },

  async updateCandidate(candidateId: string, payload: Record<string, unknown>) {
    const { data } = await apiClient.patch<CandidateDetail>(
      `/candidates/${encodeURIComponent(candidateId)}`,
      payload,
    )
    return data
  },

  async getCandidateNotes(candidateId: string) {
    const { data } = await apiClient.get<PaginatedResponse<CandidateNote>>(
      `/candidates/${encodeURIComponent(candidateId)}/notes`,
    )
    return data.items
  },

  async addCandidateNote(candidateId: string, content: string) {
    const { data } = await apiClient.post<CandidateNote>(
      `/candidates/${encodeURIComponent(candidateId)}/notes`,
      { content },
    )
    return data
  },

  async updateCandidateNote(candidateId: string, noteId: string, content: string) {
    const { data } = await apiClient.patch<CandidateNote>(
      `/candidates/${encodeURIComponent(candidateId)}/notes/${encodeURIComponent(noteId)}`,
      { content },
    )
    return data
  },

  async deleteCandidateNote(candidateId: string, noteId: string) {
    await apiClient.delete(
      `/candidates/${encodeURIComponent(candidateId)}/notes/${encodeURIComponent(noteId)}`,
    )
  },

  async addCandidateTag(candidateId: string, name: string) {
    const { data } = await apiClient.post<CandidateTag>(
      `/candidates/${encodeURIComponent(candidateId)}/tags`,
      { name },
    )
    return data
  },

  async removeCandidateTag(candidateId: string, tagId: string) {
    await apiClient.delete(
      `/candidates/${encodeURIComponent(candidateId)}/tags/${encodeURIComponent(tagId)}`,
    )
  },

  async getPipelineApplications(includeCandidateProfiles = true): Promise<UiPipelineApplication[]> {
    const [{ data: applicationPage }, candidates] = await Promise.all([
      apiClient.get<PaginatedResponse<ApiApplication>>('/pipeline/applications', {
        params: { page: 1, page_size: 100 },
      }),
      includeCandidateProfiles ? getCandidateSummaries() : Promise.resolve([]),
    ])
    const candidateMap = new Map(candidates.map(candidate => [candidate.id, candidate]))
    return applicationPage.items
      .filter(application => application.status !== 'withdrawn')
      .flatMap(application => {
        const candidate = candidateMap.get(application.candidate_id) ?? {
          id: application.candidate_id,
          name: application.candidate_name,
          initials: application.candidate_name.split(/\s+/).map(part => part[0] ?? '').slice(0, 2).join('').toUpperCase(),
          role: application.job_title,
          jobId: application.job_id,
          location: null,
          experience: null,
          experience_years: null,
          stage: application.status,
          score: null,
          email: application.candidate_email,
          phone: null,
          skills: [],
          missing: null,
          education: null,
          source: application.source,
          created_at: application.created_at,
          updated_at: application.updated_at,
        } satisfies CandidateSummary
        return [{
          ...toUiCandidate(candidate, application),
          applicationId: application.id,
          jobId: application.job_id,
          role: application.job_title,
          stage: titleCase(application.status) as UiPipelineApplication['stage'],
          experience: experienceLabel(candidate.experience_years),
          score: candidate.score,
        }]
      })
  },

  async transitionApplication(
    applicationId: string,
    stage: string,
    reason?: string,
  ): Promise<ApiApplication> {
    const { data } = await apiClient.patch<ApiApplication>(
      `/pipeline/applications/${encodeURIComponent(applicationId)}/stage`,
      { stage: stage.toLowerCase(), ...(reason ? { reason } : {}) },
    )
    return data
  },

  async getInterviews(params: {
    page?: number
    page_size?: number
    status?: ApiInterviewStatus
    starts_after?: string
    starts_before?: string
    sort_order?: 'asc' | 'desc'
  } = {}) {
    const { data } = await apiClient.get<PaginatedResponse<ApiInterview>>('/interviews', {
      params: queryString({ page: 1, page_size: 100, sort_order: 'asc', ...params }),
    })
    return data
  },

  async createInterview(payload: Required<InterviewWritePayload>) {
    const { data } = await apiClient.post<ApiInterview>('/interviews', payload)
    return data
  },

  async updateInterview(
    interviewId: string,
    payload: Partial<InterviewWritePayload> & { status?: ApiInterviewStatus },
  ) {
    const { data } = await apiClient.patch<ApiInterview>(
      `/interviews/${encodeURIComponent(interviewId)}`,
      payload,
    )
    return data
  },

  async getInterviewFeedback(interviewId: string) {
    const { data } = await apiClient.get<ApiInterviewFeedback[]>(
      `/interviews/${encodeURIComponent(interviewId)}/feedback`,
    )
    return data
  },

  async saveInterviewFeedback(interviewId: string, rating: number, content: string) {
    const { data } = await apiClient.post<ApiInterviewFeedback>(
      `/interviews/${encodeURIComponent(interviewId)}/feedback`,
      { rating, content },
    )
    return data
  },

  async getOrganization(): Promise<OrganizationProfile> {
    const { data } = await apiClient.get<OrganizationProfile>('/organization')
    return data
  },

  async updateOrganization(payload: Partial<Omit<OrganizationProfile, 'id' | 'public_slug' | 'created_at'>>) {
    const { data } = await apiClient.patch<OrganizationProfile>('/organization', payload)
    return data
  },

  async getOrganizationUsers(): Promise<OrganizationUser[]> {
    const { data } = await apiClient.get<OrganizationUser[]>('/organization/users')
    return data
  },

  async createOrganizationUser(payload: {
    full_name: string
    email: string
    password: string
    role: StaffRole
  }): Promise<OrganizationUser> {
    const { data } = await apiClient.post<OrganizationUser>('/organization/users', payload)
    return data
  },

  async getNotifications(params: { page?: number; page_size?: number; unread_only?: boolean } = {}) {
    const { data } = await apiClient.get<PaginatedResponse<ApiNotification>>('/notifications', {
      params: queryString({ page: 1, page_size: 25, ...params }),
    })
    return data
  },

  async markNotificationRead(notificationId: string) {
    await apiClient.patch(`/notifications/${encodeURIComponent(notificationId)}/read`)
  },

  async markAllNotificationsRead() {
    const { data } = await apiClient.post<{ updated: number }>('/notifications/read-all')
    return data
  },

  async getPublicJobs(params: { search?: string; location?: string } = {}) {
    const path = `/public/organizations/${encodeURIComponent(publicOrganizationSlug)}/jobs`
    const { data } = await apiClient.get<PaginatedResponse<ApiJob>>(path, {
      params: queryString({ page: 1, page_size: 100, ...params }),
    })
    return data.items.map(toUiJob)
  },

  async getPublicJob(jobId: string): Promise<ApiJobDetail> {
    const path = `/public/organizations/${encodeURIComponent(publicOrganizationSlug)}/jobs/${encodeURIComponent(jobId)}`
    const { data } = await apiClient.get<ApiJobDetail>(path)
    return data
  },

  async getCandidateApplications(candidateId?: string) {
    const path = candidateId
      ? `/candidates/${encodeURIComponent(candidateId)}/applications`
      : '/applications'
    const { data } = await apiClient.get<PaginatedResponse<ApiApplication>>(path, {
      params: { page: 1, page_size: 100 },
    })
    return data.items
  },

  async withdrawApplication(applicationId: string) {
    const { data } = await apiClient.post<ApiApplication>(
      `/applications/${encodeURIComponent(applicationId)}/withdraw`,
    )
    return data
  },

  async submitCareerApplication(jobId: string, coverLetter: string, resumeFile: File) {
    const { data: application } = await apiClient.post<ApiApplication>(
      `/public/jobs/${encodeURIComponent(jobId)}/applications`,
      { cover_letter: coverLetter || null },
    )
    const formData = new FormData()
    formData.append('file', resumeFile)
    try {
      await apiClient.post(
        `/candidates/${encodeURIComponent(application.candidate_id)}/resumes`,
        formData,
        { headers: { 'Content-Type': 'multipart/form-data' } },
      )
    } catch (uploadFailure) {
      throw new ApplicationSubmittedResumeUploadError(application, uploadFailure)
    }
    return application
  },

  async listResumes(candidateId: string) {
    const { data } = await apiClient.get<PaginatedResponse<ResumeMetadata>>(
      `/candidates/${encodeURIComponent(candidateId)}/resumes`,
      { params: { page: 1, page_size: 100 } },
    )
    return data.items
  },

  async uploadResume(candidateId: string, file: File) {
    const formData = new FormData()
    formData.append('file', file)
    const { data } = await apiClient.post<ResumeMetadata>(
      `/candidates/${encodeURIComponent(candidateId)}/resumes`,
      formData,
      { headers: { 'Content-Type': 'multipart/form-data' } },
    )
    return data
  },

  async uploadResumeBatch(candidateId: string, files: File[]) {
    const formData = new FormData()
    files.forEach(file => formData.append('files', file))
    const { data } = await apiClient.post<BulkResumeUploadResult>(
      `/candidates/${encodeURIComponent(candidateId)}/resumes/bulk`,
      formData,
      { headers: { 'Content-Type': 'multipart/form-data' } },
    )
    return data
  },

  async startResumeParsing(resumeId: string) {
    const { data } = await apiClient.post<ResumeParseStatus['latest_attempt']>(
      `/resumes/${encodeURIComponent(resumeId)}/parsing`,
    )
    return data
  },

  async retryResumeParsing(resumeId: string) {
    const { data } = await apiClient.post<NonNullable<ResumeParseStatus['latest_attempt']>>(
      `/resumes/${encodeURIComponent(resumeId)}/parsing/retry`,
    )
    return data
  },

  async getResumeParsingStatus(resumeId: string) {
    const { data } = await apiClient.get<ResumeParseStatus>(
      `/resumes/${encodeURIComponent(resumeId)}/parsing`,
    )
    return data
  },

  async getResumeParsingResult(resumeId: string) {
    const { data } = await apiClient.get<ResumeParseResult>(
      `/resumes/${encodeURIComponent(resumeId)}/parsing/result`,
    )
    return data
  },

  async approveResumeParsing(resumeId: string, fields: string[]) {
    const { data } = await apiClient.post(
      `/resumes/${encodeURIComponent(resumeId)}/parsing/approve`,
      { fields },
    )
    return data
  },

  async downloadResume(resumeId: string) {
    const { data } = await apiClient.get<Blob>(
      `/resumes/${encodeURIComponent(resumeId)}/download`,
      { responseType: 'blob' },
    )
    return data
  },

  async activateResume(resumeId: string) {
    const { data } = await apiClient.post<ResumeMetadata>(
      `/resumes/${encodeURIComponent(resumeId)}/activate`,
    )
    return data
  },

  async deleteResume(resumeId: string) {
    await apiClient.delete(`/resumes/${encodeURIComponent(resumeId)}`)
  },

  toJobDetailView: mapJobDetail,
}
