import { useState, type FormEvent } from 'react'
import { CalendarDays, CheckCircle2, Clock3, MapPin, UploadCloud, ArrowDownToLine, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { EmptyState, ErrorState, LoadingState } from '../components/AsyncStates'
import { apiErrorMessage } from '../services/apiClient'
import { atsService, type CandidateDetailBundle } from '../services/atsService'
import { useRole } from '../app/RoleContext'
import type { ApiApplication } from '../types/ats'
import { titleCase } from '../types/ats'

function useCandidateProfile() {
  return useQuery({
    queryKey: ['my-candidate-profile'],
    queryFn: atsService.getMyCandidate,
  })
}

function useCandidateResumes(candidateId: string | undefined) {
  return useQuery({
    queryKey: ['candidate-resumes', candidateId],
    queryFn: () => atsService.listResumes(candidateId ?? ''),
    enabled: Boolean(candidateId),
  })
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function interviewTime(value: string, timezone: string) {
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: 'medium',
      timeStyle: 'short',
      timeZone: timezone,
    }).format(new Date(value))
  } catch {
    return new Date(value).toLocaleString()
  }
}

function ApplicationsTable({ applications }: { applications: ApiApplication[] }) {
  const queryClient = useQueryClient()
  const [pendingWithdraw, setPendingWithdraw] = useState<ApiApplication | null>(null)
  const [error, setError] = useState('')
  const withdrawMutation = useMutation({
    mutationFn: atsService.withdrawApplication,
    onSuccess: async () => {
      setPendingWithdraw(null)
      setError('')
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['my-candidate-profile'] }),
        queryClient.invalidateQueries({ queryKey: ['candidate-dashboard'] }),
      ])
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Application could not be withdrawn.')),
  })
  if (applications.length === 0) {
    return <EmptyState title="No applications yet" description="Your applications will appear here after you apply to an open role." action={<Link className="primary-button" to="/careers/jobs">Browse jobs</Link>} />
  }
  return <>
    {error && <div className="inline-error" role="alert">{error}</div>}
    {pendingWithdraw && <section className="panel rejection-prompt" role="dialog" aria-modal="true" aria-labelledby="withdraw-title">
      <h2 id="withdraw-title">Withdraw application?</h2><p>Your application for {pendingWithdraw.job_title} will be marked withdrawn.</p>
      <div className="button-row">
        <button className="danger-button" type="button" disabled={withdrawMutation.isPending} onClick={() => withdrawMutation.mutate(pendingWithdraw.id)}>{withdrawMutation.isPending ? 'Withdrawing…' : 'Confirm withdrawal'}</button>
        <button className="secondary-button" type="button" onClick={() => setPendingWithdraw(null)}>Keep application</button>
      </div>
    </section>}
    <article className="panel"><div className="table-wrap">
      <table><thead><tr><th>Role</th><th>Applied</th><th>Status</th><th>Actions</th></tr></thead><tbody>
        {applications.map(application => <tr key={application.id}>
          <td><b>{application.job_title}</b></td><td>{new Date(application.applied_at).toLocaleDateString()}</td>
          <td><span className="stage-pill">{titleCase(application.status)}</span></td>
          <td>{application.status === 'applied' ? <button className="ghost-button" type="button" onClick={() => setPendingWithdraw(application)}>Withdraw</button> : '—'}</td>
        </tr>)}
      </tbody></table>
    </div></article>
  </>
}

function ResumeManager({ candidate }: { candidate: CandidateDetailBundle }) {
  const queryClient = useQueryClient()
  const resumesQuery = useCandidateResumes(candidate.id)
  const [error, setError] = useState('')
  const uploadMutation = useMutation({
    mutationFn: (file: File) => atsService.uploadResume(candidate.id, file),
    onSuccess: async () => {
      setError('')
      await queryClient.invalidateQueries({ queryKey: ['candidate-resumes', candidate.id] })
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Resume upload failed.')),
  })
  const activateMutation = useMutation({
    mutationFn: atsService.activateResume,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['candidate-resumes', candidate.id] }),
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Resume could not be activated.')),
  })
  const deleteMutation = useMutation({
    mutationFn: atsService.deleteResume,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['candidate-resumes', candidate.id] }),
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Resume could not be deleted.')),
  })
  const download = async (resumeId: string, filename: string) => {
    try {
      saveBlob(await atsService.downloadResume(resumeId), filename)
    } catch (downloadError) {
      setError(apiErrorMessage(downloadError, 'Resume download failed.'))
    }
  }
  return <section className="panel form-summary">
    <h2>Resume versions</h2>
    {resumesQuery.isLoading && <p className="muted">Loading resumes…</p>}
    {resumesQuery.isError && <p className="inline-error">Resume list could not be loaded.</p>}
    {(resumesQuery.data ?? []).map(resume => <div className="resume-file" key={resume.id}>
      <b>{resume.original_filename}</b><small>Version {resume.version_number} · {resume.file_type.toUpperCase()} · {resume.processing_status}</small>
      {resume.is_active && <small>Active resume</small>}
      <div className="button-row">
        <button className="ghost-button" type="button" onClick={() => void download(resume.id, resume.original_filename)}><ArrowDownToLine size={14} />Download</button>
        {!resume.is_active && <button className="ghost-button" type="button" onClick={() => activateMutation.mutate(resume.id)}>Set active</button>}
        <button className="ghost-button" type="button" onClick={() => deleteMutation.mutate(resume.id)} disabled={deleteMutation.isPending}><Trash2 size={14} />Delete</button>
      </div>
    </div>)}
    <label className="secondary-button" style={{ cursor: 'pointer' }}><UploadCloud size={16} />Upload new version
      <input type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" hidden onChange={event => {
        const file = event.target.files?.[0]
        if (file) uploadMutation.mutate(file)
        event.currentTarget.value = ''
      }} />
    </label>
    {uploadMutation.isPending && <p className="muted">Uploading…</p>}
    {error && <div className="inline-error" role="alert">{error}</div>}
  </section>
}

function CandidateProfileForm({ candidate }: { candidate: CandidateDetailBundle }) {
  const queryClient = useQueryClient()
  const [error, setError] = useState('')
  const updateMutation = useMutation({
    mutationFn: (payload: Record<string, unknown>) => atsService.updateCandidate(candidate.id, payload),
    onSuccess: async () => {
      setError('')
      await queryClient.invalidateQueries({ queryKey: ['my-candidate-profile'] })
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Profile could not be saved.')),
  })
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    updateMutation.mutate({
      name: String(values.get('name') ?? '').trim(),
      phone: String(values.get('phone') ?? '').trim() || null,
      location: String(values.get('location') ?? '').trim() || null,
      professional_summary: String(values.get('professional_summary') ?? '').trim() || null,
      linkedin_url: String(values.get('linkedin_url') ?? '').trim() || null,
      github_url: String(values.get('github_url') ?? '').trim() || null,
      portfolio_url: String(values.get('portfolio_url') ?? '').trim() || null,
      notice_period_days: values.get('notice_period_days') === '' ? null : Number(values.get('notice_period_days')),
    })
  }
  return <form className="form-layout" onSubmit={submit}>
    <section className="panel form-panel">
      <h2>Personal information</h2>
      <div className="form-grid">
        <label>Full name<input name="name" defaultValue={candidate.name} required minLength={2} maxLength={255} /></label>
        <label>Email<input type="email" value={candidate.email} readOnly /></label>
        <label>Phone<input name="phone" defaultValue={candidate.phone ?? ''} maxLength={32} /></label>
        <label>Location<input name="location" defaultValue={candidate.location ?? ''} maxLength={255} /></label>
        <label>LinkedIn URL<input name="linkedin_url" type="url" defaultValue={candidate.linkedin_url ?? ''} /></label>
        <label>GitHub URL<input name="github_url" type="url" defaultValue={candidate.github_url ?? ''} /></label>
        <label>Portfolio URL<input name="portfolio_url" type="url" defaultValue={candidate.portfolio_url ?? ''} /></label>
        <label>Notice period (days)<input name="notice_period_days" type="number" min="0" max="365" defaultValue={candidate.notice_period_days ?? ''} /></label>
      </div>
      <label>Professional summary<textarea name="professional_summary" rows={5} defaultValue={candidate.professional_summary ?? ''} maxLength={10_000} /></label>
      {error && <div className="inline-error" role="alert">{error}</div>}
      <button className="primary-button" type="submit" disabled={updateMutation.isPending}>{updateMutation.isPending ? 'Saving…' : 'Save profile'}</button>
    </section>
    <ResumeManager candidate={candidate} />
  </form>
}

export function CandidatePortalPage({ section = 'dashboard' }: { section?: string }) {
  const { user } = useRole()
  const candidateQuery = useCandidateProfile()
  const interviewsQuery = useQuery({
    queryKey: ['candidate-interviews'],
    queryFn: () => atsService.getInterviews(),
    enabled: section === 'interviews' && Boolean(candidateQuery.data),
  })
  const jobsQuery = useQuery({
    queryKey: ['candidate-recommended-jobs'],
    queryFn: () => atsService.getPublicJobs(),
    enabled: section === 'dashboard',
  })
  if (candidateQuery.isLoading) return <LoadingState label="Loading your candidate profile..." />
  if (candidateQuery.isError) {
    return <ErrorState description="Your candidate profile could not be loaded." onRetry={() => candidateQuery.refetch()} />
  }
  const candidate = candidateQuery.data
  if (!candidate) {
    return <><div className="page-header"><div><p className="eyebrow">Candidate portal</p><h1>Profile link pending</h1><p>Your account is not linked to an organization candidate profile yet.</p></div></div><EmptyState title="Contact the careers team" description="Ask the organization to link your existing candidate profile to this account. This protects against duplicate profiles." /></>
  }
  const applications = candidate.applications

  if (section === 'applications') {
    return <><div className="page-header"><div><p className="eyebrow">Candidate portal</p><h1>My applications</h1><p>Track applications submitted from your account.</p></div></div><ApplicationsTable applications={applications} /></>
  }
  if (section === 'profile') {
    return <><div className="page-header"><div><p className="eyebrow">Candidate portal</p><h1>Profile</h1><p>Keep your candidate information and resume versions up to date.</p></div></div><CandidateProfileForm key={candidate.updated_at} candidate={candidate} /></>
  }
  if (section === 'interviews') {
    if (interviewsQuery.isLoading) return <LoadingState label="Loading your interviews..." />
    if (interviewsQuery.isError) {
      return <ErrorState description="Your interview schedule could not be loaded." onRetry={() => interviewsQuery.refetch()} />
    }
    const interviews = interviewsQuery.data?.items ?? []
    return <>
      <div className="page-header"><div><p className="eyebrow">Candidate portal</p><h1>Interviews</h1><p>Review upcoming interviews and meeting details for your applications.</p></div></div>
      {interviews.length === 0
        ? <EmptyState title="No interviews scheduled" description="Interviews for your applications will appear here when the hiring team schedules them." />
        : <div className="interview-list">{interviews.map(interview => <article className="panel interview-entry" key={interview.id}>
          <div className="interview-row"><span className="interview-icon"><CalendarDays size={18} /></span><div>
            <b>{interview.title}</b><p>{interview.job_title} · {interview.interviewer_name} · {interview.status}</p>
            <small><Clock3 size={13} />{interviewTime(interview.scheduled_start, interview.timezone)} – {interviewTime(interview.scheduled_end, interview.timezone)} ({interview.timezone})</small>
            {interview.location && <small><MapPin size={13} />{interview.location}</small>}
          </div>{interview.meeting_url && <a className="secondary-button" href={interview.meeting_url} target="_blank" rel="noreferrer">Join meeting</a>}</div>
        </article>)}</div>}
    </>
  }
  if (jobsQuery.isError) {
    return <ErrorState description="Recommended roles could not be loaded." onRetry={() => jobsQuery.refetch()} />
  }
  const activeApplications = applications.filter(application => !['withdrawn', 'rejected', 'hired'].includes(application.status))
  const profileFields = [candidate.phone, candidate.location, candidate.professional_summary, candidate.skills.length ? 'skills' : null, candidate.experience_records.length ? 'experience' : null, candidate.education_records.length ? 'education' : null]
  const profileCompletion = Math.round(profileFields.filter(Boolean).length / profileFields.length * 100)

  return <>
    <div className="page-header"><div><p className="eyebrow">Candidate portal</p><h1>Welcome back, {user?.full_name.split(' ')[0] ?? candidate.name.split(' ')[0]}</h1><p>Your applications and candidate profile at a glance.</p></div><Link className="primary-button" to="/careers/jobs">Browse jobs</Link></div>
    <div className="stat-grid">
      <div className="stat-card"><span>Applications</span><strong>{applications.length}</strong><small>{activeApplications.length} active</small></div>
      <div className="stat-card"><span>Current applications</span><strong>{activeApplications.length}</strong><small>Based on your application status</small></div>
      <div className="stat-card"><span>Profile completion</span><strong>{profileCompletion}%</strong><small>Calculated from profile fields</small></div>
    </div>
    <div className="dashboard-grid">
      <article className="panel"><div className="panel-header"><div><h2>Application progress</h2><p>Latest status for your applications</p></div><Link className="text-link" to="/candidate/applications">View all</Link></div>
        {applications.length === 0 ? <EmptyState title="No applications yet" description="Apply to an open role to see progress here." action={<Link className="primary-button" to="/careers/jobs">Browse jobs</Link>} /> : <div className="application-progress">{applications.slice(0, 5).map(application => <div key={application.id}><CheckCircle2 /><span><b>{application.job_title} · {titleCase(application.status)}</b><small>Applied {new Date(application.applied_at).toLocaleDateString()}</small></span></div>)}</div>}
      </article>
      <article className="panel"><div className="panel-header"><div><h2>Open roles</h2><p>Current opportunities</p></div></div>
        {jobsQuery.isLoading && <p className="muted">Loading open roles…</p>}
        {(jobsQuery.data ?? []).slice(0, 4).map(job => <Link className="quick-action" key={job.id} to={`/careers/jobs/${job.id}`}><span className="quick-icon"><MapPin size={16} /></span><span><b>{job.title}</b><small>{job.location}</small></span></Link>)}
      </article>
    </div>
  </>
}
