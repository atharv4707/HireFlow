// This default matches the initial organization created by the bootstrap script.
// Deployments can override it with VITE_PUBLIC_ORGANIZATION_SLUG.
export const publicOrganizationSlug =
  import.meta.env.VITE_PUBLIC_ORGANIZATION_SLUG?.trim() || 'hireflow-careers'
