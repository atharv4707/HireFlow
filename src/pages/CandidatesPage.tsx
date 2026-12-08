import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDownToLine, ArrowLeft, Mail, MapPin, Pencil, Phone, Tag, Trash2 } from 'lucide-react'
import { PageHeader } from './RecruiterPages'
import { EmptyState, ErrorState, LoadingState } from '../components/AsyncStates'
import { apiErrorMessage } from '../services/apiClient'
import { atsService, type BulkResumeUploadResult, type CandidateNote } from '../services/atsService'
import type { ApiApplicationStatus } from '../types/ats'
import { titleCase } from '../types/ats'

const stages: ApiApplicationStatus[] = ['applied', 'screening', 'interview', 'offer', 'hired', 'rejected']
const transitionStages = stages.filter(stage => stage !== 'applied')

export function CandidatesPage() {
  const [query, setQuery] = useState('')
  const [stage, setStage] = useState('All')
  const [matchJobId, setMatchJobId] = useState('')
  const [matchFilters, setMatchFilters] = useState({
    minimumScore: '',
    stage: '',
    skill: '',
    location: '',
    minExperience: '',
    maxExperience: '',
    maxNoticePeriodDays: '',
    education: '',
  })
  const [appliedMatchFilters, setAppliedMatchFilters] = useState(matchFilters)
  const candidatesQuery = useQuery({ queryKey: ['candidates'], queryFn: () => atsService.getCandidates() })
  const jobsQuery = useQuery({ queryKey: ['jobs', 'matching'], queryFn: () => atsService.getJobs({ status: 'open' }) })
  const matchesQuery = useQuery({
    queryKey: ['job-matches', matchJobId, appliedMatchFilters],
    queryFn: () => atsService.getJobMatches(matchJobId, {
      minimum_score: appliedMatchFilters.minimumScore ? Number(appliedMatchFilters.minimumScore) : undefined,
      stage: appliedMatchFilters.stage ? appliedMatchFilters.stage as ApiApplicationStatus : undefined,
      skill: appliedMatchFilters.skill || undefined,
      location: appliedMatchFilters.location || undefined,
      min_experience: appliedMatchFilters.minExperience ? Number(appliedMatchFilters.minExperience) : undefined,
      max_experience: appliedMatchFilters.maxExperience ? Number(appliedMatchFilters.maxExperience) : undefined,
      max_notice_period_days: appliedMatchFilters.maxNoticePeriodDays ? Number(appliedMatchFilters.maxNoticePeriodDays) : undefined,
      education: appliedMatchFilters.education || undefined,
    }),
    enabled: Boolean(matchJobId),
  })
  if (candidatesQuery.isLoading) return <LoadingState label="Loading candidates..." />
  if (candidatesQuery.isError) {
    return <ErrorState description="Candidates could not be loaded." onRetry={() => candidatesQuery.refetch()} />
  }
  const filtered = (candidatesQuery.data ?? []).filter(candidate => (
    `${candidate.name} ${candidate.email} ${candidate.skills.join(' ')}`.toLowerCase().includes(query.toLowerCase())
    && (stage === 'All' || Boolean(candidate.applicationId && candidate.stage === stage))
  ))
  return (
    <>
      <PageHeader title="Candidates" subtitle="Search candidates and review their organization profile and applications." />
      <div className="toolbar">
        <label className="table-search">
          <input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search name, email or skill..." />
        </label>
        <select value={stage} onChange={event => setStage(event.target.value)} aria-label="Filter by application stage">
          <option>All</option>{stages.map(value => <option key={value} value={titleCase(value)}>{titleCase(value)}</option>)}
        </select>
      </div>
      <section className="panel" style={{ marginBottom: 20 }}>
        <div className="panel-header">
          <div>
            <h2>Rank applicants for a job</h2>
            <p className="muted">Transparent heuristic using configured job skills, experience, location, and completed resume parsing.</p>
          </div>
        </div>
        <form className="toolbar" onSubmit={event => { event.preventDefault(); setAppliedMatchFilters(matchFilters) }}>
          <label>Open job
            <select value={matchJobId} onChange={event => setMatchJobId(event.target.value)}>
              <option value="">Select a job</option>
              {(jobsQuery.data ?? []).filter(job => job.status === 'Open').map(job => (
                <option key={job.id} value={job.id}>{job.title}</option>
              ))}
            </select>
          </label>
          <label>Minimum score
            <input type="number" min="0" max="100" value={matchFilters.minimumScore} onChange={event => setMatchFilters({ ...matchFilters, minimumScore: event.target.value })} />
          </label>
          <label>Stage
            <select value={matchFilters.stage} onChange={event => setMatchFilters({ ...matchFilters, stage: event.target.value })}>
              <option value="">All active stages</option>{stages.map(value => <option key={value} value={value}>{titleCase(value)}</option>)}
            </select>
          </label>
          <label>Skill
            <input value={matchFilters.skill} onChange={event => setMatchFilters({ ...matchFilters, skill: event.target.value })} placeholder="e.g. Python" />
          </label>
          <label>Location
            <input value={matchFilters.location} onChange={event => setMatchFilters({ ...matchFilters, location: event.target.value })} />
          </label>
          <label>Experience from
            <input type="number" min="0" max="80" step="0.5" value={matchFilters.minExperience} onChange={event => setMatchFilters({ ...matchFilters, minExperience: event.target.value })} />
          </label>
          <label>Experience to
            <input type="number" min="0" max="80" step="0.5" value={matchFilters.maxExperience} onChange={event => setMatchFilters({ ...matchFilters, maxExperience: event.target.value })} />
          </label>
          <label>Max notice period (days)
            <input type="number" min="0" max="365" value={matchFilters.maxNoticePeriodDays} onChange={event => setMatchFilters({ ...matchFilters, maxNoticePeriodDays: event.target.value })} />
          </label>
          <label>Education
            <input value={matchFilters.education} onChange={event => setMatchFilters({ ...matchFilters, education: event.target.value })} />
          </label>
          <button className="secondary-button" type="submit" disabled={!matchJobId}>Rank applicants</button>
        </form>
        {jobsQuery.isError && <p className="inline-error">Open jobs could not be loaded.</p>}
        {matchesQuery.isError && <p className="inline-error">{apiErrorMessage(matchesQuery.error, 'Applicants could not be ranked.')}</p>}
        {matchJobId && matchesQuery.isLoading && <p className="muted">Calculating job matches…</p>}
        {matchJobId && matchesQuery.isSuccess && matchesQuery.data.length === 0 && (
          <p className="muted">No applicants match these filters.</p>
        )}
        {matchJobId && matchesQuery.data && matchesQuery.data.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Applicant</th><th>Score</th><th>Stage</th><th>Required skills</th><th>Why this score</th></tr></thead>
              <tbody>{matchesQuery.data.map(match => (
                <tr key={match.application_id}>
                  <td><Link to={`/recruiter/candidates/${match.candidate_id}`}>{match.candidate_name}</Link></td>
                  <td><strong>{match.score}%</strong></td>
                  <td><span className="stage-pill">{titleCase(match.application_status)}</span></td>
                  <td>{match.breakdown.required_skills_matched.join(', ') || '—'}
                    {match.breakdown.required_skills_missing.length > 0 && <small className="muted">Missing: {match.breakdown.required_skills_missing.join(', ')}</small>}
                  </td>
                  <td><details><summary>View explanation</summary><ul>{match.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul></details></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </section>
      {filtered.length === 0
        ? <EmptyState title="No candidates found" description="Candidates will appear here when their profiles are created." />
        : <article className="panel table-panel"><div className="table-wrap">
          <table><thead><tr><th>Candidate</th><th>Role</th><th>Location</th><th>Stage</th><th>Match score</th></tr></thead>
            <tbody>{filtered.map(candidate => <tr key={candidate.id}>
              <td><Link className="candidate-cell" to={`/recruiter/candidates/${candidate.id}`}>
                <span className="avatar">{candidate.initials}</span><span><b>{candidate.name}</b><small>{candidate.experience ?? 'Experience not specified'}</small></span>
              </Link></td>
              <td>{candidate.role}</td><td>{candidate.location ?? '—'}</td>
              <td>{candidate.applicationId ? <span className="stage-pill">{candidate.stage}</span> : 'No application'}</td>
              <td>{candidate.score == null ? '—' : `${candidate.score}%`}</td>
            </tr>)}</tbody>
          </table>
        </div></article>}
    </>
  )
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function CandidateDetailPage() {
  const { candidateId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [selectedApplicationId, setSelectedApplicationId] = useState('')
  const [stage, setStage] = useState<ApiApplicationStatus>('applied')
  const [reason, setReason] = useState('')
  const [note, setNote] = useState('')
  const [tagName, setTagName] = useState('')
  const [editingNote, setEditingNote] = useState<CandidateNote | null>(null)
  const [error, setError] = useState('')
  const [bulkUploadResult, setBulkUploadResult] = useState<BulkResumeUploadResult | null>(null)
  const candidateQuery = useQuery({
    queryKey: ['candidate', candidateId],
    queryFn: () => atsService.getCandidate(candidateId ?? ''),
    enabled: Boolean(candidateId),
  })
  const candidate = candidateQuery.data
  const applications = candidate?.applications ?? []
  const selectedApplication = applications.find(application => application.id === selectedApplicationId)
    ?? applications[0]
  const notesQuery = useQuery({
    queryKey: ['candidate-notes', candidateId],
    queryFn: () => atsService.getCandidateNotes(candidateId ?? ''),
    enabled: Boolean(candidateId),
  })
  const resumesQuery = useQuery({
    queryKey: ['candidate-resumes', candidateId],
    queryFn: () => atsService.listResumes(candidateId ?? ''),
    enabled: Boolean(candidateId),
  })
  useEffect(() => {
    if (selectedApplication) {
      setSelectedApplicationId(selectedApplication.id)
      setStage(selectedApplication.status)
    }
  }, [selectedApplication])

  const refreshCandidateData = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['candidate', candidateId] }),
      queryClient.invalidateQueries({ queryKey: ['candidate-notes', candidateId] }),
      queryClient.invalidateQueries({ queryKey: ['candidates'] }),
      queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
    ])
  }
  const transitionMutation = useMutation({
    mutationFn: () => atsService.transitionApplication(selectedApplication?.id ?? '', stage, reason || undefined),
    onSuccess: async () => { setError(''); setReason(''); await refreshCandidateData() },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Application stage could not be updated.')),
  })
  const noteMutation = useMutation({
    mutationFn: () => editingNote
      ? atsService.updateCandidateNote(candidateId ?? '', editingNote.id, note)
      : atsService.addCandidateNote(candidateId ?? '', note),
    onSuccess: async () => { setNote(''); setEditingNote(null); await refreshCandidateData() },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Recruiter note could not be saved.')),
  })
  const deleteNoteMutation = useMutation({
    mutationFn: (noteId: string) => atsService.deleteCandidateNote(candidateId ?? '', noteId),
    onSuccess: refreshCandidateData,
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Recruiter note could not be deleted.')),
  })
  const addTagMutation = useMutation({
    mutationFn: () => atsService.addCandidateTag(candidateId ?? '', tagName),
    onSuccess: async () => { setTagName(''); await refreshCandidateData() },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Candidate tag could not be added.')),
  })
  const removeTagMutation = useMutation({
    mutationFn: (tagId: string) => atsService.removeCandidateTag(candidateId ?? '', tagId),
    onSuccess: refreshCandidateData,
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Candidate tag could not be removed.')),
  })
  const uploadResumeMutation = useMutation({
    mutationFn: (file: File) => atsService.uploadResume(candidateId ?? '', file),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['candidate-resumes', candidateId] })
      setError('')
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Resume could not be uploaded.')),
  })
  const uploadResumeBatchMutation = useMutation({
    mutationFn: (files: File[]) => atsService.uploadResumeBatch(candidateId ?? '', files),
    onSuccess: async result => {
      setBulkUploadResult(result)
      setError('')
      await queryClient.invalidateQueries({ queryKey: ['candidate-resumes', candidateId] })
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Resume batch could not be uploaded.')),
  })
  const activateResumeMutation = useMutation({
    mutationFn: atsService.activateResume,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['candidate-resumes', candidateId] }),
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Resume could not be activated.')),
  })

  if (candidateQuery.isLoading) return <LoadingState label="Loading candidate profile..." />
  if (candidateQuery.isError || !candidate) {
    return <ErrorState description="Candidate profile could not be loaded." onRetry={() => candidateQuery.refetch()} />
  }
  const submitNote = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (note.trim()) noteMutation.mutate()
  }
  const resumeDownload = async (resumeId: string, filename: string) => {
    try {
      downloadBlob(await atsService.downloadResume(resumeId), filename)
    } catch (downloadError) {
      setError(apiErrorMessage(downloadError, 'Resume download failed.'))
    }
  }
  const currentExperience = candidate.experience_records
  const currentEducation = candidate.education_records

  return (
    <>
      <button className="back-link" type="button" onClick={() => navigate(-1)}><ArrowLeft size={16} />Back</button>
      <div className="candidate-header panel">
        <span className="avatar large">{candidate.initials}</span>
        <div className="candidate-heading">
          <h1>{candidate.name}</h1>
          <p>{candidate.role ?? 'Candidate profile'}{candidate.location ? ` · ${candidate.location}` : ''}</p>
          <div className="candidate-meta">
            <span><Mail size={14} />{candidate.email}</span>
            {candidate.phone && <span><Phone size={14} />{candidate.phone}</span>}
            {candidate.location && <span><MapPin size={14} />{candidate.location}</span>}
          </div>
        </div>
        <div className="candidate-score"><span>Match score</span><strong>{candidate.score == null ? '—' : `${candidate.score}%`}</strong></div>
      </div>
      {error && <div className="inline-error" role="alert">{error}</div>}
      <div className="detail-grid">
        <section className="panel detail-section">
          <h2>Candidate profile</h2>
          <p>{candidate.professional_summary || 'No professional summary provided.'}</p>
          <h3>Experience</h3>
          {currentExperience.length
            ? currentExperience.map(item => <div className="activity-row" key={item.id}>
              <div><b>{item.title} · {item.company}</b><small>{item.start_date} – {item.is_current ? 'Present' : item.end_date ?? '—'}</small>
                {item.description && <p>{item.description}</p>}{item.technologies.length > 0 && <div className="skill-row">{item.technologies.map(value => <span key={value}>{value}</span>)}</div>}
              </div>
            </div>)
            : <p className="muted">No experience records provided.</p>}
          <h3>Education</h3>
          {currentEducation.length
            ? currentEducation.map(item => <p key={item.id}><b>{item.degree || 'Education'}{item.field_of_study ? `, ${item.field_of_study}` : ''}</b> · {item.institution}</p>)
            : <p>{candidate.education || 'No education records provided.'}</p>}
          <h3>Skills</h3>
          {candidate.skills.length
            ? <div className="skill-row">{candidate.skills.map(skill => <span className="matched" key={skill}>{skill}</span>)}</div>
            : <p className="muted">No skills added.</p>}
          <h3>Tags</h3>
          <form className="button-row" onSubmit={event => { event.preventDefault(); if (tagName.trim()) addTagMutation.mutate() }}>
            <input aria-label="New candidate tag" value={tagName} onChange={event => setTagName(event.target.value)} maxLength={50} placeholder="Add a tag" />
            <button className="secondary-button" type="submit" disabled={!tagName.trim() || addTagMutation.isPending}>{addTagMutation.isPending ? 'Adding…' : 'Add tag'}</button>
          </form>
          <div className="skill-row">{candidate.tags.map(tag => <span key={tag.id}>{tag.name}<button type="button" className="tag-remove" aria-label={`Remove ${tag.name} tag`} onClick={() => removeTagMutation.mutate(tag.id)}>×</button></span>)}</div>
          {candidate.projects.length > 0 && <>
            <h3>Projects</h3>{candidate.projects.map(project => <p key={project.id}><b>{project.name}</b>{project.description ? ` — ${project.description}` : ''}</p>)}
          </>}
        </section>
        <aside className="detail-aside">
          <section className="panel">
            <h2>Applications</h2>
            {applications.length === 0
              ? <p className="muted">No applications found for this candidate.</p>
              : <>
                <label>Job application<select value={selectedApplication?.id ?? ''} onChange={event => {
                  setSelectedApplicationId(event.target.value)
                  const selected = applications.find(application => application.id === event.target.value)
                  if (selected) setStage(selected.status)
                }}>
                  {applications.map(application => <option value={application.id} key={application.id}>{application.job_title}</option>)}
                </select></label>
                {selectedApplication && <>
                  <p className="muted">Current stage: {titleCase(selectedApplication.status)}</p>
                  {selectedApplication.status === 'withdrawn'
                    ? <p className="muted">Withdrawn applications cannot be moved through the hiring pipeline.</p>
                    : <>
                      <label>Update stage<select value={stage} onChange={event => setStage(event.target.value as ApiApplicationStatus)}>
                        {selectedApplication.status === 'applied' && <option value="applied" disabled>Applied (current)</option>}
                        {transitionStages.map(value => <option key={value} value={value}>{titleCase(value)}</option>)}
                      </select></label>
                      {stage === 'rejected' && <label>Rejection reason<textarea rows={3} value={reason} onChange={event => setReason(event.target.value)} required /></label>}
                      <button className="secondary-button" type="button" onClick={() => transitionMutation.mutate()} disabled={transitionMutation.isPending || stage === selectedApplication.status || (stage === 'rejected' && !reason.trim())}>
                        {transitionMutation.isPending ? 'Updating…' : 'Update stage'}
                      </button>
                    </>}
                </>}
              </>}
          </section>
          <section className="panel">
            <div className="panel-header"><h2>Recruiter notes</h2><Tag size={16} /></div>
            <form onSubmit={submitNote}>
              <textarea rows={4} value={note} onChange={event => setNote(event.target.value)} placeholder={editingNote ? 'Edit note...' : 'Add an internal note...'} required />
              <div className="button-row">
                <button className="secondary-button" type="submit" disabled={noteMutation.isPending || !note.trim()}>{noteMutation.isPending ? 'Saving…' : editingNote ? 'Save edit' : 'Add note'}</button>
                {editingNote && <button className="ghost-button" type="button" onClick={() => { setEditingNote(null); setNote('') }}>Cancel</button>}
              </div>
            </form>
            {notesQuery.isError && <p className="inline-error">Notes could not be loaded.</p>}
            {(notesQuery.data ?? []).map(item => <div className="activity-row" key={item.id}>
              <div><b>Recruiter note</b><small>{new Date(item.created_at).toLocaleString()}</small><p>{item.content}</p>
                <button className="ghost-button" type="button" onClick={() => { setEditingNote(item); setNote(item.content) }}><Pencil size={14} />Edit</button>
                <button className="ghost-button" type="button" onClick={() => deleteNoteMutation.mutate(item.id)} disabled={deleteNoteMutation.isPending}><Trash2 size={14} />Delete</button>
              </div>
            </div>)}
          </section>
          <section className="panel">
            <div className="panel-header"><h2>Resume versions</h2></div>
            {resumesQuery.isLoading && <p className="muted">Loading resumes…</p>}
            {resumesQuery.isError && <p className="inline-error">Resume list could not be loaded.</p>}
            {(resumesQuery.data ?? []).map(resume => <div className="activity-row" key={resume.id}>
              <div><b>{resume.original_filename}</b><small>Version {resume.version_number} · {resume.file_type.toUpperCase()} · {resume.processing_status}</small>
                <div className="button-row">
                  <button className="ghost-button" type="button" onClick={() => void resumeDownload(resume.id, resume.original_filename)}><ArrowDownToLine size={14} />Download</button>
                  {!resume.is_active && <button className="ghost-button" type="button" onClick={() => activateResumeMutation.mutate(resume.id)}>Set active</button>}
                </div>
              </div>
            </div>)}
            <label className="secondary-button" style={{ cursor: 'pointer' }}>
              Upload resume versions<input type="file" multiple accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" hidden disabled={uploadResumeMutation.isPending || uploadResumeBatchMutation.isPending} onChange={event => {
                const files = Array.from(event.target.files ?? [])
                setBulkUploadResult(null)
                if (files.length > 10) {
                  setError('Select no more than 10 resume files at a time.')
                } else if (files.length === 1) {
                  uploadResumeMutation.mutate(files[0])
                } else if (files.length > 1) {
                  uploadResumeBatchMutation.mutate(files)
                }
                event.currentTarget.value = ''
              }} />
            </label>
            {uploadResumeMutation.isPending && <p className="muted">Uploading resume…</p>}
            {uploadResumeBatchMutation.isPending && <p className="muted">Uploading resume versions…</p>}
            {bulkUploadResult && <div className="muted" role="status">
              <p>{bulkUploadResult.uploaded} uploaded · {bulkUploadResult.failed} failed.</p>
              {bulkUploadResult.failed > 0 && <ul>{bulkUploadResult.results.filter(item => !item.success).map(item =>
                <li key={`${item.filename}-${item.status_code}`}>{item.filename}: {item.error}</li>,
              )}</ul>}
            </div>}
          </section>
        </aside>
      </div>
    </>
  )
}
