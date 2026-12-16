/** Title row at the top of each tab, with optional action buttons on the right. */
export function PageHeader({ title, subtitle, children }) {
  return (
    <div className="page-header">
      <div>
        <h1>{title}</h1>
        {subtitle && <p className="page-subtitle">{subtitle}</p>}
      </div>
      {children && <div className="page-actions">{children}</div>}
    </div>
  )
}

export function RefreshButton({ onClick, loading }) {
  return (
    <button type="button" className="btn" onClick={onClick} disabled={loading}>
      <span className={loading ? 'refresh-icon spinning' : 'refresh-icon'} aria-hidden="true">
        ↻
      </span>
      {loading ? 'Refreshing…' : 'Refresh'}
    </button>
  )
}
