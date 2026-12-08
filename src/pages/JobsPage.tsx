import { useEffect, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { BriefcaseBusiness, MapPin, MoreHorizontal, Trash2 } from 'lucide-react'
import { PageHeader } from './RecruiterPages'
import { EmptyState, ErrorState, LoadingState } from '../components/AsyncStates'
import { apiErrorMessage } from '../services/apiClient'
import { atsService, type JobWritePayload } from '../services/atsService'
import type { ApiJobDetail, UiJob } from '../types/ats'

export function JobsPage() {
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('All')
  const navigate = useNavigate()
  const jobsQuery = useQuery({ queryKey: ['jobs'], queryFn: () => atsService.getJobs() })
  if (jobsQuery.isLoading) return <LoadingState label="Loading jobs..." />
  if (jobsQuery.isError) {
    return <ErrorState description="Jobs could not be loaded." onRetry={() => jobsQuery.refetch()} />
  }
  const filtered = (jobsQuery.data ?? []).filter(job =>
    job.title.toLowerCase().includes(query.toLowerCase())
    && (status === 'All' || job.status === status),
  )
  return (
    <>
      <PageHeader title="Jobs" subtitle="Manage requisitions and their hiring activity." action="Create job" actionTo="/recruiter/jobs/new" />
      <div className="toolbar">
        <label className="table-search">
          <input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search jobs..." />
        </label>
        <select value={status} onChange={event => setStatus(event.target.value)}>
          <option>All</option><option>Open</option><option>Draft</option><option>Paused</option><option>Closed</option>
        </select>
      </div>
      {filtered.length === 0
        ? <EmptyState title="No jobs found" description="Try a different search or status filter." />
        : <div className="job-grid">{filtered.map(job => (
          <JobCard key={job.id} job={job} onOpen={() => navigate(`/recruiter/jobs/${job.id}`)} />
        ))}</div>}
    </>
  )
}

function JobCard({ job, onOpen }: { job: UiJob; onOpen: () => void }) {
  return (
    <article className="job-card">
      <div className="job-card-top">
        <span className={`status-pill ${job.status.toLowerCase()}`}>{job.status}</span>
        <button type="button" className="icon-button" aria-label={`More actions for ${job.title}`} onClick={onOpen}>
          <MoreHorizontal size={18} />
        </button>
      </div>
      <h2>{job.title}</h2>
      <p><MapPin size={15} />{job.location}</p>
      <p><BriefcaseBusiness size={15} />{job.type} · {job.experience}</p>
      {job.skills.length > 0 && <div className="skill-row">{job.skills.map(skill => <span key={skill}>{skill}</span>)}</div>}
      <div className="job-card-footer">
        <span><b>{job.applicants}</b> applicants</span>
        <Link className="text-link" to={`/recruiter/jobs/${job.id}`}>View job</Link>
      </div>
    </article>
  )
}

function numberOrNull(value: FormDataEntryValue | null): number | null {
  if (typeof value !== 'string' || value.trim() === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function jobPayload(form: HTMLFormElement, status: JobWritePayload['status']): JobWritePayload {
  const values = new FormData(form)
  return {
    title: String(values.get('title') ?? '').trim(),
    description: String(values.get('description') ?? '').trim(),
    department: String(values.get('department') ?? '').trim() || null,
    location: String(values.get('location') ?? '').trim(),
    employment_type: String(values.get('employment_type') ?? 'full-time') as JobWritePayload['employment_type'],
    experience_min: numberOrNull(values.get('experience_min')),
    experience_max: numberOrNull(values.get('experience_max')),
    salary_min: numberOrNull(values.get('salary_min')),
    salary_max: numberOrNull(values.get('salary_max')),
    salary_currency: String(values.get('salary_currency') ?? 'INR').toUpperCase(),
    required_skills: String(values.get('required_skills') ?? '').split(',').map(value => value.trim()).filter(Boolean),
    preferred_skills: String(values.get('preferred_skills') ?? '').split(',').map(value => value.trim()).filter(Boolean),
    status,
  }
}

export function JobDetailPage({ create = false }: { create?: boolean }) {
  const { jobId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [error, setError] = useState('')
  const [status, setStatus] = useState<JobWritePayload['status']>('draft')
  const jobQuery = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => atsService.getJob(jobId ?? ''),
    enabled: !create && Boolean(jobId),
  })
  useEffect(() => {
    if (jobQuery.data) setStatus(jobQuery.data.status)
  }, [jobQuery.data])
  const saveMutation = useMutation({
    mutationFn: (payload: JobWritePayload) => create
      ? atsService.createJob(payload)
      : atsService.updateJob(jobId ?? '', payload),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['jobs'] })
      await queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      navigate('/recruiter/jobs')
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Job could not be saved.')),
  })
  const closeMutation = useMutation({
    mutationFn: () => atsService.closeJob(jobId ?? ''),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['jobs'] })
      navigate('/recruiter/jobs')
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Job could not be closed.')),
  })

  if (!create && jobQuery.isLoading) return <LoadingState label="Loading job..." />
  if (!create && jobQuery.isError) {
    return <ErrorState description="Job details could not be loaded." onRetry={() => jobQuery.refetch()} />
  }
  const existing = jobQuery.data
  const currentStatus = status

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    saveMutation.mutate(jobPayload(event.currentTarget, currentStatus))
  }

  return (
    <>
      <PageHeader
        title={create ? 'Create job' : existing?.title ?? 'Job details'}
        subtitle={create ? 'Add a requisition and candidate requirements.' : 'Edit requisition details and hiring requirements.'}
      />
      <form className="form-layout" onSubmit={submit}>
        <section className="panel form-panel">
          <div className="panel-header">
            <h2>Job information</h2>
            <label className="inline-field">Status
              <select name="status" value={currentStatus} onChange={event => setStatus(event.target.value as JobWritePayload['status'])}>
                <option value="draft">Draft</option><option value="open">Open</option><option value="paused">Paused</option><option value="closed">Closed</option>
              </select>
            </label>
          </div>
          <div className="form-grid">
            <label>Job title<input name="title" defaultValue={existing?.title ?? ''} required minLength={2} maxLength={255} /></label>
            <label>Department<input name="department" defaultValue={existing?.department ?? ''} /></label>
            <label>Location<input name="location" defaultValue={existing?.location ?? ''} required /></label>
            <label>Employment type
              <select name="employment_type" defaultValue={existing?.employment_type ?? 'full-time'}>
                <option value="full-time">Full-time</option><option value="part-time">Part-time</option><option value="contract">Contract</option><option value="internship">Internship</option>
              </select>
            </label>
            <label>Minimum experience (years)<input name="experience_min" type="number" min="0" max="80" step="0.1" defaultValue={existing?.experience_min ?? ''} /></label>
            <label>Maximum experience (years)<input name="experience_max" type="number" min="0" max="80" step="0.1" defaultValue={existing?.experience_max ?? ''} /></label>
            <label>Minimum salary<input name="salary_min" type="number" min="0" step="0.01" defaultValue={existing?.salary_min ?? ''} /></label>
            <label>Maximum salary<input name="salary_max" type="number" min="0" step="0.01" defaultValue={existing?.salary_max ?? ''} /></label>
            <label>Currency<input name="salary_currency" defaultValue={existing?.salary_currency ?? 'INR'} minLength={3} maxLength={3} /></label>
          </div>
          <label>Job description<textarea name="description" defaultValue={existing?.description ?? ''} rows={7} required maxLength={50_000} /></label>
          <label>Required skills (comma separated)<input name="required_skills" defaultValue={existing?.required_skills.join(', ') ?? ''} /></label>
          <label>Preferred skills (comma separated)<input name="preferred_skills" defaultValue={existing?.preferred_skills.join(', ') ?? ''} /></label>
          {error && <div className="inline-error" role="alert">{error}</div>}
        </section>
        <aside className="panel form-summary">
          <h2>Publishing checklist</h2>
          <label className="check-row"><input type="checkbox" checked readOnly /> Job details complete</label>
          <label className="check-row"><input type="checkbox" /> Hiring team assigned</label>
          <label className="check-row"><input type="checkbox" /> Interview plan created</label>
          <button className="primary-button" type="submit" disabled={saveMutation.isPending}>
            {saveMutation.isPending ? 'Saving…' : create ? 'Create job' : 'Save changes'}
          </button>
          {existing && (
            <button
              className="danger-button"
              type="button"
              onClick={() => closeMutation.mutate()}
              disabled={closeMutation.isPending}
            >
              <Trash2 size={16} />{closeMutation.isPending ? 'Closing…' : 'Close job'}
            </button>
          )}
        </aside>
      </form>
    </>
  )
}

export function mapJobDetailForPage(job: ApiJobDetail) {
  return atsService.toJobDetailView(job)
}
