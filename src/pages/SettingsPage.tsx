import { useState, type FormEvent } from 'react'
import { Building2, ShieldCheck, Users } from 'lucide-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRole } from '../app/RoleContext'
import { EmptyState, ErrorState, LoadingState } from '../components/AsyncStates'
import { apiErrorMessage } from '../services/apiClient'
import { atsService } from '../services/atsService'
import type { StaffRole } from '../types/ats'

export function SettingsPage({ section = 'general' }: { section?: string }) {
  const { user, role } = useRole()
  const queryClient = useQueryClient()
  const isUsers = section === 'users'
  const isCompany = section === 'company'
  const title = isUsers ? 'Users & roles' : isCompany ? 'Company settings' : 'Account settings'
  const description = isUsers
    ? 'Organization members and their current access roles.'
    : isCompany
      ? 'Organization profile and public careers portal details.'
      : 'Your authenticated account details.'
  const organizationQuery = useQuery({
    queryKey: ['organization'],
    queryFn: atsService.getOrganization,
    enabled: isCompany,
  })
  const usersQuery = useQuery({
    queryKey: ['organization-users'],
    queryFn: atsService.getOrganizationUsers,
    enabled: isUsers,
  })
  const [saveError, setSaveError] = useState('')
  const [memberError, setMemberError] = useState('')
  const updateMutation = useMutation({
    mutationFn: atsService.updateOrganization,
    onSuccess: async () => {
      setSaveError('')
      await queryClient.invalidateQueries({ queryKey: ['organization'] })
    },
    onError: mutationError => setSaveError(apiErrorMessage(mutationError, 'Company settings could not be saved.')),
  })
  const createMemberMutation = useMutation({
    mutationFn: atsService.createOrganizationUser,
    onSuccess: async () => {
      setMemberError('')
      await queryClient.invalidateQueries({ queryKey: ['organization-users'] })
      const form = document.getElementById('create-team-member') as HTMLFormElement | null
      form?.reset()
    },
    onError: mutationError => setMemberError(apiErrorMessage(mutationError, 'The account could not be created.')),
  })
  const submitOrganization = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    updateMutation.mutate({
      name: String(values.get('name') ?? '').trim(),
      website: String(values.get('website') ?? '').trim() || null,
      industry: String(values.get('industry') ?? '').trim() || null,
      size: String(values.get('size') ?? '').trim() || null,
      address: String(values.get('address') ?? '').trim() || null,
    })
  }
  const submitTeamMember = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    createMemberMutation.mutate({
      full_name: String(values.get('full_name') ?? '').trim(),
      email: String(values.get('email') ?? '').trim(),
      password: String(values.get('password') ?? ''),
      role: String(values.get('role') ?? 'recruiter') as StaffRole,
    })
  }

  return <>
    <div className="page-header"><div><p className="eyebrow">Workspace administration</p><h1>{title}</h1><p>{description}</p></div></div>
    {!isUsers && !isCompany && <div className="settings-layout">
      <nav className="settings-nav" aria-label="Settings sections">
        <button className="active" type="button"><ShieldCheck size={17} />Account</button>
      </nav>
      <section className="panel form-panel">
        <h2>Signed-in account</h2>
        <dl className="account-details">
          <div><dt>Name</dt><dd>{user?.full_name ?? '—'}</dd></div>
          <div><dt>Email</dt><dd>{user?.email ?? '—'}</dd></div>
          <div><dt>Role</dt><dd>{role ?? '—'}</dd></div>
        </dl>
        <p className="muted">Profile editing, password changes, and notification preferences do not have backend endpoints yet.</p>
      </section>
    </div>}
    {isCompany && organizationQuery.isLoading && <LoadingState label="Loading organization settings..." />}
    {isCompany && organizationQuery.isError && <ErrorState description="Organization settings could not be loaded." onRetry={() => organizationQuery.refetch()} />}
    {isCompany && organizationQuery.data && <form className="panel form-panel organization-form" onSubmit={submitOrganization} key={organizationQuery.data.name}>
      <h2>Organization profile</h2>
      <div className="form-grid">
        <label>Organization name<input name="name" defaultValue={organizationQuery.data.name} required minLength={2} maxLength={255} /></label>
        <label>Website<input name="website" type="url" defaultValue={organizationQuery.data.website ?? ''} maxLength={500} /></label>
        <label>Industry<input name="industry" defaultValue={organizationQuery.data.industry ?? ''} maxLength={100} /></label>
        <label>Organization size<input name="size" defaultValue={organizationQuery.data.size ?? ''} maxLength={50} placeholder="e.g. 51-200" /></label>
      </div>
      <label>Address<textarea name="address" rows={3} defaultValue={organizationQuery.data.address ?? ''} maxLength={1000} /></label>
      <div><b>Careers portal slug</b><p className="muted">{organizationQuery.data.public_slug}</p><small className="muted">The slug is managed by the backend and cannot be changed here.</small></div>
      {saveError && <div className="inline-error" role="alert">{saveError}</div>}
      {updateMutation.isSuccess && <div className="inline-success" role="status">Organization settings saved.</div>}
      <button className="primary-button" type="submit" disabled={updateMutation.isPending || role !== 'admin'}>{updateMutation.isPending ? 'Saving…' : 'Save company settings'}</button>
    </form>}
    {isUsers && usersQuery.isLoading && <LoadingState label="Loading organization users..." />}
    {isUsers && usersQuery.isError && <ErrorState description="Organization users could not be loaded." onRetry={() => usersQuery.refetch()} />}
    {isUsers && usersQuery.data && <section className="panel">
      <div className="panel-header"><div><h2>Organization team</h2><p>Recruiters, administrators, and interviewers in this workspace.</p></div><Users size={18} /></div>
      {role === 'admin' && <form id="create-team-member" className="form-panel" onSubmit={submitTeamMember}>
        <h3>Add a staff account</h3>
        <p className="muted">Create a company account for a recruiter, interviewer, or another admin. Share the password with them securely.</p>
        <div className="form-grid">
          <label>Full name<input name="full_name" autoComplete="name" required minLength={2} maxLength={255} /></label>
          <label>Email address<input name="email" autoComplete="email" required type="email" maxLength={255} /></label>
          <label>Role<select name="role" defaultValue="recruiter"><option value="recruiter">Recruiter</option><option value="interviewer">Interviewer</option><option value="admin">Admin</option></select></label>
          <label>Temporary password<input name="password" autoComplete="new-password" required type="password" minLength={8} maxLength={128} /></label>
        </div>
        {memberError && <div className="inline-error" role="alert">{memberError}</div>}
        {createMemberMutation.isSuccess && <div className="inline-success" role="status">Staff account created.</div>}
        <button className="primary-button" type="submit" disabled={createMemberMutation.isPending}>{createMemberMutation.isPending ? 'Creating…' : 'Create staff account'}</button>
      </form>}
      {usersQuery.data.length === 0
        ? <EmptyState title="No team members found" description="Organization users will appear here when provisioned." />
        : <div className="table-wrap"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th></tr></thead><tbody>
          {usersQuery.data.map(member => <tr key={member.id}><td>{member.full_name}</td><td>{member.email}</td><td>{member.role}</td><td>{member.status}</td></tr>)}
        </tbody></table></div>}
      {role !== 'admin' && <p className="muted">Ask an Admin to create or change staff accounts. Public sign-up is for candidates.</p>}
    </section>}
    {(isUsers || isCompany) && <div className="capability-icons" aria-hidden="true"><Users size={18} /><Building2 size={18} /></div>}
  </>
}
