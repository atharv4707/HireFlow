import { useState, type FormEvent } from 'react'
import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, MapPin, Search } from 'lucide-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { EmptyState, ErrorState, LoadingState } from '../components/AsyncStates'
import { apiErrorMessage } from '../services/apiClient'
import { ApplicationSubmittedResumeUploadError, atsService } from '../services/atsService'
import { useRole } from '../app/RoleContext'
import type { ApiJobDetail } from '../types/ats'
import { titleCase } from '../types/ats'

export function CareersPage({ detail = false }: { detail?: boolean }) {
  const { jobId } = useParams()
  const [query, setQuery] = useState('')
  const [location, setLocation] = useState('All locations')
  const jobsQuery = useQuery({
    queryKey: ['public-jobs'],
    queryFn: () => atsService.getPublicJobs(),
  })
  const detailQuery = useQuery({
    queryKey: ['public-job', jobId],
    queryFn: () => atsService.getPublicJob(jobId ?? ''),
    enabled: detail && Boolean(jobId),
  })
  if (detail && detailQuery.isLoading) return <CareersShell><LoadingState label="Loading job..." /></CareersShell>
  if (detail && detailQuery.isError) {
    return <CareersShell><ErrorState title="Job unavailable" description="This role may have closed or no longer exists." onRetry={() => detailQuery.refetch()} /></CareersShell>
  }
  if (jobsQuery.isLoading && !detail) return <CareersShell><LoadingState label="Loading open roles..." /></CareersShell>
  if (jobsQuery.isError && !detail) {
    return <CareersShell><ErrorState description="Open roles could not be loaded." onRetry={() => jobsQuery.refetch()} /></CareersShell>
  }

  const selected = detailQuery.data
  const allJobs = jobsQuery.data ?? []
  const locations = [...new Set(allJobs.map(job => job.location))]
  const filtered = allJobs.filter(job =>
    job.title.toLowerCase().includes(query.toLowerCase())
    && (location === 'All locations' || job.location === location),
  )

  if (detail && selected) {
    return <CareersShell><PublicJobDetail job={selected} /></CareersShell>
  }
  return (
    <CareersShell>
      <section className="careers-hero">
        <p className="eyebrow">Careers at HireFlow</p>
        <h1>Build work that moves people forward.</h1>
        <p>Explore open roles and apply directly through this careers portal.</p>
      </section>
      <section className="careers-jobs">
        <div className="toolbar">
          <label className="table-search"><Search size={16} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search open roles" /></label>
          <select value={location} onChange={event => setLocation(event.target.value)} aria-label="Filter by location">
            <option>All locations</option>{locations.map(value => <option key={value}>{value}</option>)}
          </select>
        </div>
        {filtered.length === 0
          ? <EmptyState title="No open roles found" description="Try another search or check back later." />
          : <div className="public-job-grid">{filtered.map(job => <Link className="public-job-card" key={job.id} to={`/careers/jobs/${job.id}`}>
            <div><p className="eyebrow">{job.type}</p><h2>{job.title}</h2><p><MapPin size={14} />{job.location}</p></div><span>View role →</span>
          </Link>)}</div>}
      </section>
    </CareersShell>
  )
}

function PublicJobDetail({ job }: { job: ApiJobDetail }) {
  const experience = job.experience_min == null && job.experience_max == null
    ? 'Experience not specified'
    : `${job.experience_min ?? 0}–${job.experience_max ?? '+'} years`
  return <>
    <button className="back-link" type="button" onClick={() => history.back()}><ArrowLeft size={16} />All jobs</button>
    <article className="public-job-detail">
      <div><p className="eyebrow">Open position</p><h1>{job.title}</h1><p className="public-meta">{job.location} · {titleCase(job.employment_type)} · {experience}</p></div>
      <Link className="primary-button" to={`/careers/apply/${job.id}`} state={{ from: `/careers/apply/${job.id}` }}>Apply now</Link>
      <section><h2>About the role</h2><p>{job.description}</p>
        <h2>Requirements</h2>{job.required_skills.length > 0
          ? <div className="skill-row">{job.required_skills.map(skill => <span key={skill}>{skill}</span>)}</div>
          : <p>No specific skills listed.</p>}
        {job.preferred_skills.length > 0 && <><h2>Preferred skills</h2><div className="skill-row">{job.preferred_skills.map(skill => <span key={skill}>{skill}</span>)}</div></>}
      </section>
    </article>
  </>
}

function CareersShell({ children }: { children: ReactNode }) {
  return <div className="public-shell"><header className="public-header"><Link className="brand public-brand" to="/careers"><span className="brand-mark">H</span><span>HireFlow</span></Link><nav><Link to="/careers/jobs">Open roles</Link><Link className="secondary-button" to="/login">Sign in</Link></nav></header><main>{children}</main></div>
}

export function JobApplicationPage() {
  const { jobId } = useParams()
  const queryClient = useQueryClient()
  const { role } = useRole()
  const [submitted, setSubmitted] = useState(false)
  const [error, setError] = useState('')
  const [resumeUploadWarning, setResumeUploadWarning] = useState('')
  const jobQuery = useQuery({
    queryKey: ['public-job', jobId],
    queryFn: () => atsService.getPublicJob(jobId ?? ''),
    enabled: Boolean(jobId),
  })
  const applyMutation = useMutation({
    mutationFn: ({ coverLetter, resume }: { coverLetter: string; resume: File }) =>
      atsService.submitCareerApplication(jobId ?? '', coverLetter, resume),
    onSuccess: async () => {
      setSubmitted(true)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['candidate-applications'] }),
        queryClient.invalidateQueries({ queryKey: ['candidate-dashboard'] }),
      ])
    },
    onError: async mutationError => {
      if (mutationError instanceof ApplicationSubmittedResumeUploadError) {
        setSubmitted(true)
        setResumeUploadWarning(mutationError.message)
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ['candidate-applications'] }),
          queryClient.invalidateQueries({ queryKey: ['candidate-dashboard'] }),
        ])
      } else {
        setError(apiErrorMessage(mutationError, 'Application could not be submitted.'))
      }
    },
  })
  if (jobQuery.isLoading) return <CareersShell><LoadingState label="Loading application..." /></CareersShell>
  if (jobQuery.isError || !jobQuery.data) {
    return <CareersShell><ErrorState title="Job unavailable" description="This role may have closed or no longer exists." onRetry={() => jobQuery.refetch()} /></CareersShell>
  }
  const job = jobQuery.data
  if (submitted) return <CareersShell><section className="application-confirmation"><div className="success-icon">✓</div><h1>Application submitted</h1><p>Your application for {job.title} was received.</p>{resumeUploadWarning && <div className="inline-error" role="alert">{resumeUploadWarning} Upload the resume later from your candidate profile.</div>}<div className="button-row"><Link className="primary-button" to="/candidate/applications">View applications</Link><Link className="secondary-button" to="/candidate/profile">Manage resume</Link></div></section></CareersShell>
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    const formData = new FormData(event.currentTarget)
    const resume = formData.get('resume')
    if (!(resume instanceof File) || resume.size === 0) {
      setError('Select a PDF or DOCX resume to apply.')
      return
    }
    applyMutation.mutate({
      coverLetter: String(formData.get('cover_letter') ?? ''),
      resume,
    })
  }
  return (
    <CareersShell>
      <section className="application-layout">
        <div><p className="eyebrow">Application</p><h1>{job.title}</h1><p className="public-meta">{job.location} · {titleCase(job.employment_type)}</p></div>
        {!role && <div className="inline-error" role="status">Sign in or create a candidate account before applying. <Link to="/login" state={{ from: `/careers/apply/${job.id}` }}>Sign in</Link></div>}
        {role && role !== 'candidate' && <div className="inline-error" role="status">This application flow is for candidate accounts.</div>}
        <form className="application-form" onSubmit={submit}>
          <h2>Apply with your candidate profile</h2>
          <p>Your profile details are taken from your signed-in candidate account.</p>
          <label className="resume-upload">Resume (PDF or DOCX)<input name="resume" required type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" /><span>Select the resume to attach to your profile and application.</span></label>
          <label>Cover letter (optional)<textarea name="cover_letter" rows={5} maxLength={10_000} /></label>
          {error && <div className="inline-error" role="alert">{error}</div>}
          <button className="primary-button" type="submit" disabled={!role || role !== 'candidate' || applyMutation.isPending}>
            {applyMutation.isPending ? 'Submitting…' : 'Submit application'}
          </button>
        </form>
      </section>
    </CareersShell>
  )
}
