import { useState, type FormEvent } from 'react'
import { Building2, ShieldCheck, Users } from 'lucide-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRole } from '../app/RoleContext'
import { EmptyState, ErrorState, LoadingState } from '../components/AsyncStates'
import { apiErrorMessage } from '../services/apiClient'
import { atsService } from '../services/atsService'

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
  const updateMutation = useMutation({
    mutationFn: atsService.updateOrganization,
    onSuccess: async () => {
      setSaveError('')
      await queryClient.invalidateQueries({ queryKey: ['organization'] })
    },
    onError: mutationError => setSaveError(apiErrorMessage(mutationError, 'Company settings could not be saved.')),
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
      {usersQuery.data.length === 0
        ? <EmptyState title="No team members found" description="Organization users will appear here when provisioned." />
        : <div className="table-wrap"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th></tr></thead><tbody>
          {usersQuery.data.map(member => <tr key={member.id}><td>{member.full_name}</td><td>{member.email}</td><td>{member.role}</td><td>{member.status}</td></tr>)}
        </tbody></table></div>}
      <p className="muted">Invitations, role changes, and email delivery are not configured, so this page is read-only.</p>
    </section>}
    {(isUsers || isCompany) && <div className="capability-icons" aria-hidden="true"><Users size={18} /><Building2 size={18} /></div>}
  </>
}
