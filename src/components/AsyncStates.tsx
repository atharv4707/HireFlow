export function LoadingState({ label = 'Loading...' }: { label?: string }) {
  return <div className="async-state" role="status"><span className="loading-spinner" /><span>{label}</span></div>
}

export function EmptyState({ title, description, action }: { title: string; description: string; action?: React.ReactNode }) {
  return <div className="empty-state async-empty"><div className="empty-mark">—</div><h3>{title}</h3><p>{description}</p>{action}</div>
}

export function ErrorState({ title = 'Something went wrong', description = 'Please try again.', onRetry }: { title?: string; description?: string; onRetry?: () => void }) {
  return <div className="empty-state async-empty" role="alert"><div className="empty-mark error-mark">!</div><h3>{title}</h3><p>{description}</p>{onRetry && <button className="secondary-button" type="button" onClick={onRetry}>Try again</button>}</div>
}
