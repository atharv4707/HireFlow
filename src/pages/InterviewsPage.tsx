import { useState, type FormEvent } from 'react'
import { CalendarDays, Check, Clock3, ExternalLink, MapPin, Pencil, Star, Video, X } from 'lucide-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { EmptyState, ErrorState, LoadingState } from '../components/AsyncStates'
import { apiErrorMessage } from '../services/apiClient'
import { atsService } from '../services/atsService'
import type { ApiInterview, ApiInterviewStatus, ApiInterviewType, InterviewWritePayload } from '../types/ats'
import { useRole } from '../app/RoleContext'
import { PageHeader } from './RecruiterPages'

function localDateTime(value?: string) {
  if (!value) return ''
  const date = new Date(value)
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function dateLabel(value: string, timezone: string) {
  const date = new Date(value)
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: 'medium',
      timeStyle: 'short',
      timeZone: timezone,
    }).format(date)
  } catch {
    return date.toLocaleString()
  }
}

type InterviewSave =
  | { kind: 'update'; id: string; payload: InterviewWritePayload }
  | { kind: 'create'; payload: Required<InterviewWritePayload> }

function FeedbackPanel({ interview }: { interview: ApiInterview }) {
  const queryClient = useQueryClient()
  const feedbackQuery = useQuery({
    queryKey: ['interview-feedback', interview.id],
    queryFn: () => atsService.getInterviewFeedback(interview.id),
  })
  const [error, setError] = useState('')
  const feedbackMutation = useMutation({
    mutationFn: (values: { rating: number; content: string }) =>
      atsService.saveInterviewFeedback(interview.id, values.rating, values.content),
    onSuccess: async () => {
      setError('')
      await queryClient.invalidateQueries({ queryKey: ['interview-feedback', interview.id] })
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Feedback could not be saved.')),
  })
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    feedbackMutation.mutate({
      rating: Number(values.get('rating')),
      content: String(values.get('content') ?? '').trim(),
    })
  }
  return <section className="feedback-card">
    <h3>Interview feedback</h3>
    {feedbackQuery.isLoading && <p className="muted">Loading feedback…</p>}
    {feedbackQuery.isError && <p className="inline-error">Feedback could not be loaded.</p>}
    {(feedbackQuery.data ?? []).map(feedback => <div key={feedback.id} className="activity-row">
      <Star size={15} /><p><b>{feedback.submitted_by_name} · {feedback.rating}/5</b><span>{feedback.content}</span></p>
    </div>)}
    <form className="feedback-form" onSubmit={submit}>
      <label>Rating<select name="rating" defaultValue="4"><option value="5">5 — Excellent</option><option value="4">4 — Strong</option><option value="3">3 — Meets expectations</option><option value="2">2 — Needs improvement</option><option value="1">1 — Poor</option></select></label>
      <label>Feedback<textarea name="content" rows={3} required minLength={1} maxLength={8000} placeholder="Summarize the interview feedback…" /></label>
      {error && <div className="inline-error" role="alert">{error}</div>}
      <button className="secondary-button" type="submit" disabled={feedbackMutation.isPending}>{feedbackMutation.isPending ? 'Saving…' : 'Save feedback'}</button>
    </form>
  </section>
}

export function InterviewsPage() {
  const { role } = useRole()
  const queryClient = useQueryClient()
  const canManage = role === 'admin' || role === 'recruiter'
  const interviewsQuery = useQuery({
    queryKey: ['interviews'],
    queryFn: () => atsService.getInterviews(),
  })
  const applicationsQuery = useQuery({
    queryKey: ['interview-applications'],
    queryFn: () => atsService.getPipelineApplications(false),
    enabled: canManage,
  })
  const teamQuery = useQuery({
    queryKey: ['organization-users'],
    queryFn: atsService.getOrganizationUsers,
    enabled: canManage,
  })
  const [editing, setEditing] = useState<ApiInterview | null>(null)
  const [formError, setFormError] = useState('')
  const saveMutation = useMutation({
    mutationFn: (command: InterviewSave) => command.kind === 'update'
      ? atsService.updateInterview(command.id, command.payload)
      : atsService.createInterview(command.payload),
    onSuccess: async () => {
      setEditing(null)
      setFormError('')
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['interviews'] }),
        queryClient.invalidateQueries({ queryKey: ['pipeline'] }),
      ])
    },
    onError: mutationError => setFormError(apiErrorMessage(mutationError, 'Interview could not be saved.')),
  })
  const statusMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: ApiInterviewStatus }) =>
      atsService.updateInterview(id, { status }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['interviews'] }),
    onError: mutationError => setFormError(apiErrorMessage(mutationError, 'Interview status could not be updated.')),
  })

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setFormError('')
    const values = new FormData(event.currentTarget)
    const localStart = String(values.get('scheduled_start') ?? '')
    const localEnd = String(values.get('scheduled_end') ?? '')
    const payload: InterviewWritePayload = {
      title: String(values.get('title') ?? '').trim(),
      interview_type: String(values.get('interview_type')) as ApiInterviewType,
      scheduled_start: new Date(localStart).toISOString(),
      scheduled_end: new Date(localEnd).toISOString(),
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
      meeting_url: String(values.get('meeting_url') ?? '').trim() || null,
      location: String(values.get('location') ?? '').trim() || null,
    }
    if (editing) {
      saveMutation.mutate({ kind: 'update', id: editing.id, payload })
    } else {
      saveMutation.mutate({
        kind: 'create',
        payload: {
          ...payload,
          application_id: String(values.get('application_id')),
          interviewer_user_id: String(values.get('interviewer_user_id')),
        },
      })
    }
  }

  if (interviewsQuery.isLoading) return <LoadingState label="Loading interview schedule…" />
  if (interviewsQuery.isError) {
    return <ErrorState description="Interview schedule could not be loaded." onRetry={() => interviewsQuery.refetch()} />
  }
  const interviews = interviewsQuery.data?.items ?? []
  const applications = (applicationsQuery.data ?? []).filter(application =>
    !['rejected', 'hired', 'withdrawn'].includes(application.stage.toLowerCase()),
  )
  const interviewers = (teamQuery.data ?? []).filter(member => member.role === 'interviewer' && member.status === 'active')
  const formLoading = canManage && (applicationsQuery.isLoading || teamQuery.isLoading)
  const formUnavailable = canManage && (applicationsQuery.isError || teamQuery.isError)

  return <>
    <PageHeader title="Interviews" subtitle="Schedule interviews, manage meeting details, and record feedback." />
    {canManage && <section className="panel form-panel interview-form-panel">
      <h2>{editing ? 'Reschedule interview' : 'Schedule an interview'}</h2>
      {formLoading && <p className="muted">Loading applications and interviewers…</p>}
      {formUnavailable && <div className="inline-error" role="alert">Applications or organization interviewers could not be loaded. Refresh and try again.</div>}
      {!editing && <label>Application
        <select name="application_id" form="interview-editor" required defaultValue="">
          <option value="" disabled>Select a candidate and role</option>
          {applications.map(application => <option key={application.applicationId} value={application.applicationId}>{application.name} — {application.role} ({application.stage})</option>)}
        </select>
      </label>}
      {!editing && <label>Interviewer
        <select name="interviewer_user_id" form="interview-editor" required defaultValue="">
          <option value="" disabled>Select an interviewer</option>
          {interviewers.map(interviewer => <option key={interviewer.id} value={interviewer.id}>{interviewer.full_name} · {interviewer.email}</option>)}
        </select>
      </label>}
      <form id="interview-editor" key={editing?.id ?? 'new-interview'} className="interview-editor" onSubmit={submit}>
        <div className="form-grid">
          <label>Title<input name="title" defaultValue={editing?.title ?? ''} required minLength={2} maxLength={255} placeholder="Technical interview" /></label>
          <label>Interview type<select name="interview_type" defaultValue={editing?.interview_type ?? 'video'}><option value="video">Video</option><option value="onsite">On-site</option><option value="phone">Phone</option><option value="other">Other</option></select></label>
          <label>Start time<input name="scheduled_start" type="datetime-local" defaultValue={localDateTime(editing?.scheduled_start)} required /></label>
          <label>End time<input name="scheduled_end" type="datetime-local" defaultValue={localDateTime(editing?.scheduled_end)} required /></label>
          <label>Meeting URL<input name="meeting_url" type="url" defaultValue={editing?.meeting_url ?? ''} placeholder="https://…" /></label>
          <label>Location<input name="location" defaultValue={editing?.location ?? ''} maxLength={255} placeholder="Office address or room" /></label>
        </div>
        {formError && <div className="inline-error" role="alert">{formError}</div>}
        <div className="button-row">
          <button className="primary-button" type="submit" disabled={saveMutation.isPending || formLoading || formUnavailable || (!editing && (!applications.length || !interviewers.length))}>
            {saveMutation.isPending ? 'Saving…' : editing ? 'Save schedule' : 'Schedule interview'}
          </button>
          {editing && <button className="secondary-button" type="button" onClick={() => { setEditing(null); setFormError('') }}>Cancel edit</button>}
        </div>
      </form>
    </section>}

    <section className="panel interview-list-panel">
      <div className="panel-header"><div><h2>{role === 'candidate' ? 'Your interviews' : role === 'interviewer' ? 'Assigned interviews' : 'Upcoming and past interviews'}</h2><p>All times are shown in the scheduled timezone.</p></div></div>
      {interviews.length === 0
        ? <EmptyState title="No interviews scheduled" description="Scheduled interviews for your applications will appear here." />
        : <div className="interview-list">{interviews.map(interview => <article className="interview-entry" key={interview.id}>
          <div className="interview-row">
            <span className="interview-icon">{interview.interview_type === 'video' ? <Video size={18} /> : <CalendarDays size={18} />}</span>
            <div><b>{interview.title}</b><p>{interview.candidate_name} · {interview.job_title} · {interview.interview_type}</p>
              <small><Clock3 size={13} />{dateLabel(interview.scheduled_start, interview.timezone)} – {dateLabel(interview.scheduled_end, interview.timezone)} ({interview.timezone})</small>
              {interview.location && <small><MapPin size={13} />{interview.location}</small>}
            </div>
            <span className="status-pill">{interview.status}</span>
          </div>
          <div className="button-row">
            {interview.meeting_url && <a className="secondary-button" href={interview.meeting_url} target="_blank" rel="noreferrer"><ExternalLink size={14} />Join meeting</a>}
            {canManage && interview.status === 'scheduled' && <>
              <button className="ghost-button" type="button" onClick={() => setEditing(interview)}><Pencil size={14} />Reschedule</button>
              <button className="ghost-button" type="button" onClick={() => statusMutation.mutate({ id: interview.id, status: 'completed' })} disabled={statusMutation.isPending}><Check size={14} />Complete</button>
              <button className="ghost-button" type="button" onClick={() => statusMutation.mutate({ id: interview.id, status: 'cancelled' })} disabled={statusMutation.isPending}><X size={14} />Cancel</button>
            </>}
          </div>
          {formError && <div className="inline-error" role="alert">{formError}</div>}
          {interview.status === 'completed' && role !== 'candidate' && <FeedbackPanel interview={interview} />}
        </article>)}</div>}
    </section>
  </>
}
