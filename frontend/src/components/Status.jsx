// Loading / empty / error states shared by every data tab.

export function Loading({ label = 'Loading…' }) {
  return (
    <div className="state state-loading" role="status">
      <span className="spinner" aria-hidden="true" />
      {label}
    </div>
  )
}

export function EmptyState({ title, children }) {
  return (
    <div className="state state-empty">
      <p className="state-title">{title}</p>
      {children && <p className="state-hint">{children}</p>}
    </div>
  )
}

export function ErrorBox({ error, onRetry, title = 'Could not load data', monospace = false }) {
  const message = typeof error === 'string' ? error : error?.message
  return (
    <div className={monospace ? 'error-box error-mono' : 'error-box'} role="alert">
      <div>
        <strong>{title}</strong>
        {message && <p>{message}</p>}
      </div>
      {onRetry && (
        <button type="button" className="btn btn-sm" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  )
}

/**
 * Renders the right state for a useApi() result:
 * error (nothing loaded yet) -> ErrorBox, first load -> Loading,
 * empty data -> `empty`, otherwise children(data).
 * While refreshing, the old content stays visible but dimmed.
 */
export function AsyncView({ state, isEmpty = () => false, empty, children }) {
  const { data, loading, error, reload } = state
  if (data == null) {
    if (error) return <ErrorBox error={error} onRetry={reload} />
    return <Loading />
  }
  return (
    <div className={loading ? 'is-refreshing' : undefined}>
      {error && <ErrorBox error={error} onRetry={reload} title="Refresh failed, showing the last data loaded" />}
      {isEmpty(data) ? empty : children(data)}
    </div>
  )
}
