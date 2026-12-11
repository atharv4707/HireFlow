import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { SpeedInsights } from '@vercel/speed-insights/react'
import { ProtectedAppLayout } from './components/ProtectedAppLayout'
import { AuthPage } from './pages/AuthPage'
import { DashboardPage, AnalyticsPage, NotificationsPage } from './pages/RecruiterPages'
import { JobsPage, JobDetailPage } from './pages/JobsPage'
import { CandidatesPage, CandidateDetailPage } from './pages/CandidatesPage'
import { PipelinePage } from './pages/PipelinePage'
import { InterviewsPage } from './pages/InterviewsPage'
import { ResumesPage } from './pages/ResumesPage'
import { CareersPage, JobApplicationPage } from './pages/CareersPage'
import { CandidatePortalPage } from './pages/CandidatePortalPage'
import { SettingsPage } from './pages/SettingsPage'
import { LandingPage } from './pages/LandingPage'
import { useRole } from './app/RoleContext'
import type { ReactNode } from 'react'
import { LoadingState } from './components/AsyncStates'
import type { UserRole } from './types/ats'

function homeForRole(role: UserRole | null) {
  if (role === 'candidate') return '/candidate/dashboard'
  if (role === 'admin') return '/admin/dashboard'
  if (role === 'interviewer') return '/recruiter/interviews'
  if (role === 'recruiter') return '/recruiter/dashboard'
  return '/login'
}

function RoleGuard({ roles, children }: { roles: UserRole[]; children?: ReactNode }) {
  const { role, isLoading } = useRole()
  const location = useLocation()
  if (isLoading) return <LoadingState label="Checking your session..." />
  if (!role) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (!roles.includes(role)) {
    return <Navigate to={homeForRole(role)} replace state={{ from: location.pathname }} />
  }
  return children ? <>{children}</> : <Outlet />
}

function HomeRoute() {
  const { role, isLoading } = useRole()
  if (isLoading) return <LoadingState label="Checking your session..." />
  if (role) return <Navigate to={homeForRole(role)} replace />
  return <LandingPage />
}

export default function App() {
  return (
    <>
      <Routes>
        <Route path="/login" element={<AuthPage mode="login" />} />
        <Route path="/signup" element={<AuthPage mode="signup" />} />
        <Route path="/forgot-password" element={<AuthPage mode="forgot" />} />
        <Route path="/reset-password" element={<AuthPage mode="reset" />} />
        <Route path="/verify-email" element={<AuthPage mode="verify" />} />
        <Route element={<ProtectedAppLayout />}>
          <Route path="/notifications" element={<NotificationsPage />} />
          <Route element={<RoleGuard roles={['admin', 'recruiter', 'interviewer']} />}>
            <Route path="/recruiter/dashboard" element={<DashboardPage />} />
            <Route path="/recruiter/jobs" element={<RoleGuard roles={['admin', 'recruiter']}><JobsPage /></RoleGuard>} />
            <Route path="/recruiter/jobs/new" element={<RoleGuard roles={['admin', 'recruiter']}><JobDetailPage create /></RoleGuard>} />
            <Route path="/recruiter/jobs/:jobId" element={<RoleGuard roles={['admin', 'recruiter']}><JobDetailPage /></RoleGuard>} />
            <Route path="/recruiter/candidates" element={<RoleGuard roles={['admin', 'recruiter']}><CandidatesPage /></RoleGuard>} />
            <Route path="/recruiter/candidates/:candidateId" element={<RoleGuard roles={['admin', 'recruiter']}><CandidateDetailPage /></RoleGuard>} />
            <Route path="/recruiter/pipeline" element={<PipelinePage />} />
            <Route path="/recruiter/resumes" element={<RoleGuard roles={['admin', 'recruiter']}><ResumesPage /></RoleGuard>} />
            <Route path="/recruiter/interviews" element={<InterviewsPage />} />
            <Route path="/recruiter/analytics" element={<RoleGuard roles={['admin', 'recruiter']}><AnalyticsPage /></RoleGuard>} />
            <Route path="/recruiter/notifications" element={<RoleGuard roles={['admin', 'recruiter']}><NotificationsPage /></RoleGuard>} />
            <Route path="/recruiter/settings" element={<RoleGuard roles={['recruiter']}><SettingsPage /></RoleGuard>} />
          </Route>
          <Route element={<RoleGuard roles={['candidate']} />}>
            <Route path="/candidate/dashboard" element={<CandidatePortalPage />} />
            <Route path="/candidate/applications" element={<CandidatePortalPage section="applications" />} />
            <Route path="/candidate/profile" element={<CandidatePortalPage section="profile" />} />
            <Route path="/candidate/interviews" element={<CandidatePortalPage section="interviews" />} />
          </Route>
          <Route element={<RoleGuard roles={['admin']} />}>
            <Route path="/admin/dashboard" element={<DashboardPage />} />
            <Route path="/admin/users" element={<SettingsPage section="users" />} />
            <Route path="/admin/company-settings" element={<SettingsPage section="company" />} />
          </Route>
        </Route>
        <Route path="/careers" element={<CareersPage />} />
        <Route path="/careers/jobs" element={<CareersPage />} />
        <Route path="/careers/jobs/:jobId" element={<CareersPage detail />} />
        <Route path="/careers/apply/:jobId" element={<JobApplicationPage />} />
        <Route path="/" element={<HomeRoute />} />
        <Route path="*" element={<HomeRoute />} />
      </Routes>
      <SpeedInsights />
    </>
  )
}
