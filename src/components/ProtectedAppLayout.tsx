import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { Bell, BriefcaseBusiness, CalendarDays, ChevronDown, LayoutDashboard, Search, Settings, Users, Workflow, FileScan, BarChart3, Building2 } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useRole } from '../app/RoleContext'

const recruiterItems = [
  { to: '/recruiter/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/recruiter/jobs', label: 'Jobs', icon: BriefcaseBusiness },
  { to: '/recruiter/candidates', label: 'Candidates', icon: Users },
  { to: '/recruiter/pipeline', label: 'Pipeline', icon: Workflow },
  { to: '/recruiter/resumes', label: 'Resume screening', icon: FileScan },
  { to: '/recruiter/interviews', label: 'Interviews', icon: CalendarDays },
  { to: '/recruiter/analytics', label: 'Analytics', icon: BarChart3 },
]

export function ProtectedAppLayout() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const [search, setSearch] = useState('')
  const location = useLocation()
  const navigate = useNavigate()
  const { role, user, logout } = useRole()
  const isCandidate = location.pathname.startsWith('/candidate')
  const isAdmin = location.pathname.startsWith('/admin')
  const items = role === 'interviewer'
    ? [
        { to: '/recruiter/dashboard', label: 'Overview', icon: LayoutDashboard },
        { to: '/recruiter/pipeline', label: 'Pipeline', icon: Workflow },
        { to: '/recruiter/interviews', label: 'Interviews', icon: CalendarDays },
      ]
    : isCandidate
    ? [
        { to: '/candidate/dashboard', label: 'Overview', icon: LayoutDashboard },
        { to: '/candidate/applications', label: 'My applications', icon: BriefcaseBusiness },
        { to: '/candidate/profile', label: 'Profile', icon: Users },
        { to: '/candidate/interviews', label: 'Interviews', icon: CalendarDays },
      ]
    : isAdmin
      ? [
          { to: '/admin/dashboard', label: 'Dashboard', icon: LayoutDashboard },
          { to: '/recruiter/jobs', label: 'Jobs', icon: BriefcaseBusiness },
          { to: '/recruiter/candidates', label: 'Candidates', icon: Users },
          { to: '/recruiter/pipeline', label: 'Pipeline', icon: Workflow },
          { to: '/recruiter/resumes', label: 'Resume parsing', icon: FileScan },
          { to: '/recruiter/analytics', label: 'Analytics', icon: BarChart3 },
          { to: '/admin/users', label: 'Users & roles', icon: Users },
          { to: '/admin/company-settings', label: 'Company settings', icon: Building2 },
        ]
      : recruiterItems

  return (
    <div className="app-shell">
      <aside className={mobileOpen ? 'sidebar open' : 'sidebar'}>
        <NavLink className="brand" to={role === 'candidate' ? '/candidate/dashboard' : role === 'admin' ? '/admin/dashboard' : role === 'interviewer' ? '/recruiter/interviews' : '/recruiter/dashboard'} onClick={() => setMobileOpen(false)}>
          <span className="brand-mark">H</span>
          <span>HireFlow</span>
        </NavLink>
        <nav className="sidebar-nav" aria-label="Primary navigation">
          {items.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} onClick={() => setMobileOpen(false)} className={({ isActive }) => isActive ? 'nav-item active' : 'nav-item'}>
              <Icon size={18} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        {!isCandidate && (
          <NavLink to={isAdmin ? '/admin/company-settings' : '/recruiter/settings'} className="nav-item sidebar-settings">
            <Settings size={18} /><span>Settings</span>
          </NavLink>
        )}
      </aside>
      {mobileOpen && <button className="sidebar-backdrop" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}
      <div className="main-column">
        <header className="topbar">
          <button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMobileOpen(true)}>☰</button>
          <label className="global-search">
            <Search size={16} />
            <input aria-label="Global search" value={search} onChange={e => setSearch(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') navigate(role === 'candidate' ? `/candidate/applications?search=${encodeURIComponent(search)}` : `/recruiter/candidates?search=${encodeURIComponent(search)}`) }} placeholder="Search candidates, jobs..." />
            <kbd>⌘ K</kbd>
          </label>
          <div className="topbar-actions">
            <NavLink className="icon-button" to="/notifications" aria-label="Notifications"><Bell size={18} /></NavLink>
            <div className="profile-menu-wrap"><button className="profile-button" aria-expanded={profileOpen} onClick={() => setProfileOpen(v => !v)}><span className="avatar">{user?.full_name.split(/\s+/).map(part => part[0]).slice(0, 2).join('').toUpperCase() || 'U'}</span><span className="profile-copy"><b>{user?.full_name ?? 'Account'}</b><small>{role ? role[0].toUpperCase() + role.slice(1) : 'Loading'}</small></span><ChevronDown size={15} /></button>{profileOpen && <div className="profile-menu"><button type="button" onClick={() => navigate(role === 'candidate' ? '/candidate/profile' : role === 'admin' ? '/admin/company-settings' : '/recruiter/settings')}>Profile settings</button><button type="button" onClick={() => { logout(); navigate('/login') }}>Log out</button></div>}</div>
          </div>
        </header>
        <main className="page-content"><Outlet /></main>
      </div>
    </div>
  )
}
