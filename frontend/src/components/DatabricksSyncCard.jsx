import { useState } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatDateTime } from '../format.js'

// Pushes Gold changes (since the last watermark) into a Databricks Delta table.
// The backend sends them through the SQL Statement Execution API and MERGEs on
// (case_id, version), so pressing the button twice never duplicates anything.
export default function DatabricksSyncCard() {
  const status = useApi(api.databricksStatus)
  const [busy, setBusy] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)

  const run = async (fullRefresh) => {
    setBusy(fullRefresh ? 'full' : 'incremental')
    setError(null)
    try {
      setResult(await api.databricksSync(fullRefresh))
      status.reload()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(null)
    }
  }

  const s = status.data
  const last = s && s.last
  return (
    <section className="card">
      <div className="card-header">
        <h3 className="card-title">Gold → Databricks (CDC)</h3>
      </div>
      <p className="muted" style={{ marginTop: 0 }}>
        Sends every Gold version created or closed since the last watermark to Databricks via the
        SQL Statement API and <code>MERGE</code>s it into a Delta table with Change Data Feed enabled.
        Re-running is idempotent.
      </p>
      {s && !s.configured && (
        <p className="muted">Databricks is not configured on this server.</p>
      )}
      {s && s.configured && (
        <>
          <p style={{ margin: '0 0 8px' }}>
            Target: <code>{s.target}</code>
          </p>
          {last && (
            <p className="muted" style={{ margin: '0 0 12px' }}>
              Last sync {formatDateTime(last.last_synced_at)} · {last.last_status} · watermark{' '}
              {last.watermark ? formatDateTime(last.watermark) : '—'}
            </p>
          )}
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-primary" onClick={() => run(false)} disabled={busy !== null}>
              {busy === 'incremental' ? 'Syncing… (warehouse may be starting)' : 'Sync changes to Databricks'}
            </button>
            <button type="button" className="btn" onClick={() => run(true)} disabled={busy !== null}>
              {busy === 'full' ? 'Refreshing…' : 'Full refresh'}
            </button>
          </div>
        </>
      )}
      {result && (
        <p style={{ margin: '12px 0 0' }}>
          <strong>{result.message}</strong> <span className="muted">({(result.elapsed_ms / 1000).toFixed(1)} s)</span>
        </p>
      )}
      {error && (
        <div className="error-box" style={{ marginTop: 12 }}>
          <p>{error}</p>
        </div>
      )}
    </section>
  )
}
