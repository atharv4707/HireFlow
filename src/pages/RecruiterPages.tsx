import { ArrowUpRight, BarChart3, Bell, BriefcaseBusiness, CalendarDays, Check, Download, Plus, UserCheck, Users } from 'lucide-react'
import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRole } from '../app/RoleContext'
import { EmptyState, ErrorState, LoadingState } from '../components/AsyncStates'
import { apiErrorMessage } from '../services/apiClient'
import { atsService } from '../services/atsService'
import type { ApiApplicationStatus } from '../types/ats'

export function PageHeader({ title, subtitle, action, actionTo, onAction }: {
  title: string
  subtitle: string
  action?: string
  actionTo?: string
  onAction?: () => void
}) {
  return <div className="page-header"><div><p className="eyebrow">Hiring workspace</p><h1>{title}</h1><p>{subtitle}</p></div>{action && (onAction
    ? <button className="primary-button" type="button" onClick={onAction}><Plus size={17} />{action}</button>
    : <Link className="primary-button" to={actionTo || '#'}>{action === 'Create job' && <Plus size={17} />}{action}</Link>)}</div>
}

function useDashboardData(enabled = true) {
  return useQuery({ queryKey: ['dashboard'], queryFn: () => atsService.getDashboard(), enabled })
}

function stageCount(counts: Array<{ stage: ApiApplicationStatus; count: number }>, stage: ApiApplicationStatus) {
  return counts.find(item => item.stage === stage)?.count ?? 0
}

export function DashboardPage() {
  const { user, role } = useRole()
  const dashboardQuery = useDashboardData(role !== 'interviewer')
  if (role === 'interviewer') {
    return <><PageHeader title="Interviewer workspace" subtitle="Review assigned interviews and submit feedback." /><EmptyState title="Open your interview schedule" description="Your organization’s scheduled interviews and feedback tools are available in the interviews workspace." action={<Link className="primary-button" to="/recruiter/interviews">View interview schedule</Link>} /></>
  }
  if (dashboardQuery.isLoading) return <LoadingState label="Loading dashboard..." />
  if (dashboardQuery.isError || !dashboardQuery.data) return <ErrorState description="Dashboard data could not be loaded." onRetry={() => dashboardQuery.refetch()} />
  const { applications, counts } = dashboardQuery.data
  const openJobs = dashboardQuery.data.openJobsCount
  const inProgress = ['screening', 'interview', 'offer'].reduce(
    (total, stage) => total + stageCount(counts.counts, stage as ApiApplicationStatus),
    0,
  )
  const hired = stageCount(counts.counts, 'hired')
  const visibleCounts = counts.counts.filter(item => item.stage !== 'withdrawn')
  const funnel = visibleCounts.map(item => ({ stage: item.stage[0].toUpperCase() + item.stage.slice(1), count: item.count }))
  const name = user?.full_name.split(' ')[0] ?? 'there'
  return <>
    <PageHeader title={`Welcome, ${name}`} subtitle="Live hiring activity from your organization." action="Create job" actionTo="/recruiter/jobs/new" />
    <div className="stat-grid">
      {[
        { label: 'Open jobs', value: openJobs, icon: BriefcaseBusiness },
        { label: 'Applications', value: counts.total, icon: Users },
        { label: 'In progress', value: inProgress, icon: UserCheck },
        { label: 'Hired', value: hired, icon: CalendarDays },
      ].map(({ label, value, icon: Icon }) => <article className="stat-card" key={label}>
        <div className="stat-top"><span>{label}</span><div className="stat-icon"><Icon size={18} /></div></div><strong>{value}</strong><small>Current organization totals</small>
      </article>)}
    </div>
    <div className="dashboard-grid">
      <article className="panel chart-panel"><div className="panel-header"><div><h2>Applications by stage</h2><p>Current application status counts</p></div></div>
        {funnel.length === 0 ? <EmptyState title="No pipeline activity" description="Stage counts appear when applications are submitted." /> : <div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><BarChart data={funnel} layout="vertical"><CartesianGrid strokeDasharray="3 3" horizontal={false} /><XAxis type="number" axisLine={false} tickLine={false} /><YAxis type="category" dataKey="stage" width={80} axisLine={false} tickLine={false} /><Tooltip /><Bar dataKey="count" fill="#635bff" radius={[0, 5, 5, 0]} barSize={18} /></BarChart></ResponsiveContainer></div>}
      </article>
      <article className="panel chart-panel"><div className="panel-header"><div><h2>Trend analytics</h2><p>Historical trend data</p></div></div><EmptyState title="Not available yet" description="The backend does not currently expose historical analytics or time-series aggregation." /></article>
    </div>
    <div className="dashboard-grid bottom-grid">
      <article className="panel"><div className="panel-header"><div><h2>Recent applications</h2><p>Latest records returned by the API</p></div><Link className="text-link" to="/recruiter/candidates">View candidates <ArrowUpRight size={14} /></Link></div>
        {applications.length === 0 ? <EmptyState title="No applications yet" description="New submissions will appear here." /> : <div className="table-wrap"><table><thead><tr><th>Candidate</th><th>Role</th><th>Applied</th><th>Status</th></tr></thead><tbody>{applications.slice(0, 8).map(application => <tr key={application.id}>
          <td><Link className="candidate-cell" to={`/recruiter/candidates/${application.candidate_id}`}><b>{application.candidate_name}</b></Link></td>
          <td>{application.job_title}</td><td>{new Date(application.applied_at).toLocaleDateString()}</td><td>{application.status}</td>
        </tr>)}</tbody></table></div>}
      </article>
      <article className="panel quick-panel"><div className="panel-header"><div><h2>Quick actions</h2><p>Common hiring tasks</p></div></div>
        <Link className="quick-action" to="/recruiter/jobs/new"><span className="quick-icon"><Plus size={18} /></span><span><b>Post a new job</b><small>Start with a job description</small></span><ArrowUpRight size={16} /></Link>
        <Link className="quick-action" to="/recruiter/resumes"><span className="quick-icon"><UserCheck size={18} /></span><span><b>Parse a resume</b><small>Review extracted candidate details</small></span><ArrowUpRight size={16} /></Link>
        <Link className="quick-action" to="/recruiter/interviews"><span className="quick-icon"><CalendarDays size={18} /></span><span><b>Interview tools</b><small>Schedule, manage, and review interviews</small></span><ArrowUpRight size={16} /></Link>
      </article>
    </div>
  </>
}

export function AnalyticsPage() {
  const dashboardQuery = useDashboardData()
  if (dashboardQuery.isLoading) return <LoadingState label="Loading analytics..." />
  if (dashboardQuery.isError || !dashboardQuery.data) return <ErrorState description="Analytics data could not be loaded." onRetry={() => dashboardQuery.refetch()} />
  const { jobs, counts } = dashboardQuery.data
  const jobChartData = jobs
    .map(job => ({ name: job.title, applications: job.applicants }))
    .sort((left, right) => right.applications - left.applications)
    .slice(0, 10)
  const exportCsv = () => {
    const escape = (value: string) => `"${value.replaceAll('"', '""')}"`
    const csv = ['Job,Status,Location,Applications', ...jobs.map(job => [
      escape(job.title),
      escape(job.status),
      escape(job.location),
      String(job.applicants),
    ].join(','))].join('\n')
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
    const link = document.createElement('a')
    link.href = url
    link.download = 'hireflow-job-applicants.csv'
    link.click()
    URL.revokeObjectURL(url)
  }
  const openJobs = dashboardQuery.data.openJobsCount
  const hired = stageCount(counts.counts, 'hired')
  const rejected = stageCount(counts.counts, 'rejected')
  const withdrawn = stageCount(counts.counts, 'withdrawn')
  return <>
    <PageHeader title="Analytics" subtitle="Current pipeline counts and per-job application totals." />
    <div className="stat-grid">
      <div className="stat-card"><span>Total applications</span><strong>{counts.total}</strong><small>Current organization total</small></div>
      <div className="stat-card"><span>Open jobs</span><strong>{openJobs}</strong><small>Current open requisitions</small></div>
      <div className="stat-card"><span>Hired</span><strong>{hired}</strong><small>Current stage count</small></div>
      <div className="stat-card"><span>Rejected / withdrawn</span><strong>{rejected + withdrawn}</strong><small>{rejected} rejected · {withdrawn} withdrawn</small></div>
    </div>
    <article className="panel"><div className="panel-header"><div><h2>Applications by job</h2><p>Applicant counts are calculated by the backend.</p></div><button type="button" className="secondary-button" onClick={exportCsv}><Download size={16} />Export</button></div>
      {jobChartData.length === 0 ? <EmptyState title="No jobs found" description="Job application totals will appear after jobs are created." /> : <div className="chart-wrap tall"><ResponsiveContainer width="100%" height="100%"><BarChart data={jobChartData}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="name" /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey="applications" fill="#635bff" radius={[6, 6, 0, 0]} /></BarChart></ResponsiveContainer></div>}
    </article>
    <p className="muted analytics-note"><BarChart3 size={15} /> Historical trends, time-to-hire, offer acceptance, and source-quality metrics are not available in the current API.</p>
  </>
}

export function NotificationsPage() {
  const { role } = useRole()
  const queryClient = useQueryClient()
  const [unreadOnly, setUnreadOnly] = useState(false)
  const [error, setError] = useState('')
  const notificationsQuery = useQuery({
    queryKey: ['notifications', unreadOnly],
    queryFn: () => atsService.getNotifications({ unread_only: unreadOnly }),
  })
  const readMutation = useMutation({
    mutationFn: atsService.markNotificationRead,
    onSuccess: async () => {
      setError('')
      await queryClient.invalidateQueries({ queryKey: ['notifications'] })
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Notification could not be updated.')),
  })
  const readAllMutation = useMutation({
    mutationFn: atsService.markAllNotificationsRead,
    onSuccess: async () => {
      setError('')
      await queryClient.invalidateQueries({ queryKey: ['notifications'] })
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Notifications could not be updated.')),
  })
  if (notificationsQuery.isLoading) return <LoadingState label="Loading notifications..." />
  if (notificationsQuery.isError) {
    return <ErrorState description="Notifications could not be loaded." onRetry={() => notificationsQuery.refetch()} />
  }
  const notifications = notificationsQuery.data?.items ?? []
  const targetFor = (notification: (typeof notifications)[number]) => {
    if (notification.interview_id) return role === 'candidate' ? '/candidate/interviews' : '/recruiter/interviews'
    return role === 'candidate' ? '/candidate/applications' : '/recruiter/pipeline'
  }
  return <>
    <PageHeader title="Notifications" subtitle="Application updates and interview schedule changes." />
    <div className="toolbar">
      <label className="check-row"><input type="checkbox" checked={unreadOnly} onChange={event => setUnreadOnly(event.target.checked)} />Show unread only</label>
      <button className="secondary-button" type="button" onClick={() => readAllMutation.mutate()} disabled={readAllMutation.isPending || !notifications.length}>
        <Check size={15} />{readAllMutation.isPending ? 'Updating…' : 'Mark all read'}
      </button>
    </div>
    {error && <div className="inline-error" role="alert">{error}</div>}
    {notifications.length === 0
      ? <EmptyState title={unreadOnly ? 'No unread notifications' : 'No notifications yet'} description="Application and interview updates for your account will appear here." />
      : <section className="panel notification-list">{notifications.map(notification => <article className="notification-row" key={notification.id}>
        {!notification.read_at && <span className="unread-dot" aria-label="Unread" />}
        <Bell size={17} />
        <div><b>{notification.title}</b><p>{notification.message}</p><small>{new Date(notification.created_at).toLocaleString()}</small></div>
        <Link className="text-link" to={targetFor(notification)}>{notification.interview_id ? 'View interview' : 'View application'} <ArrowUpRight size={14} /></Link>
        {!notification.read_at && <button className="ghost-button" type="button" onClick={() => readMutation.mutate(notification.id)} disabled={readMutation.isPending}>Mark read</button>}
      </article>)}</section>}
  </>
}
