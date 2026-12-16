import { useState } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatNumber } from '../format.js'
import { PageHeader, RefreshButton } from './PageHeader.jsx'
import { AsyncView, EmptyState, ErrorBox } from './Status.jsx'

const DEFAULT_QUERY = 'SELECT 1 AS hello;'

function Cell({ value }) {
  if (value === null || value === undefined) return <span className="null">NULL</span>
  if (typeof value === 'object') return <span className="mono">{JSON.stringify(value)}</span>
  if (typeof value === 'boolean') return String(value)
  return String(value)
}

function ResultTable({ result }) {
  const columns = result.columns ?? []
  const rows = result.rows ?? []
  return (
    <section className="card card-flush">
      <div className="table-summary">
        <strong>{formatNumber(result.row_count ?? rows.length)}</strong> rows
        {result.elapsed_ms != null && <span className="summary-item muted">{result.elapsed_ms} ms</span>}
        {result.truncated && (
          <span className="summary-item truncated-note">Result truncated: only the first {rows.length} rows are shown</span>
        )}
      </div>
      {rows.length === 0 ? (
        <EmptyState title="Query returned no rows" />
      ) : (
        <div className="table-wrap sql-result">
          <table className="table table-compact">
            <thead>
              <tr>
                {columns.map((c, i) => (
                  <th key={i}>{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, r) => (
                <tr key={r}>
                  {row.map((value, c) => (
                    <td key={c} className={typeof value === 'number' ? 'num' : undefined}>
                      <Cell value={value} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export default function SqlTab() {
  const examples = useApi(api.sqlExamples)
  const [query, setQuery] = useState(DEFAULT_QUERY)
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)

  async function runQuery() {
    if (!query.trim() || running) return
    setRunning(true)
    setError(null)
    try {
      setResult(await api.runSql(query))
    } catch (err) {
      setResult(null)
      setError(err.message) // HTTP 400 -> backend's "detail" text
    } finally {
      setRunning(false)
    }
  }

  return (
    <div>
      <PageHeader
        title="SQL"
        subtitle="Read-only SQL against the lakehouse tables in PostgreSQL. Pick an example or write your own."
      />

      <div className="sql-grid">
        <aside className="card sql-examples">
          <div className="card-header">
            <h3 className="card-title">Examples</h3>
            <RefreshButton onClick={examples.reload} loading={examples.loading} />
          </div>
          <AsyncView
            state={examples}
            isEmpty={(list) => list.length === 0}
            empty={<EmptyState title="No examples available" />}
          >
            {(list) => (
              <ul className="example-list">
                {list.map((ex) => (
                  <li key={ex.title}>
                    <button
                      type="button"
                      className={ex.query === query ? 'example-btn selected' : 'example-btn'}
                      onClick={() => {
                        setQuery(ex.query)
                        setError(null)
                      }}
                      title={ex.query}
                    >
                      {ex.title}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </AsyncView>
        </aside>

        <div className="stack">
          <section className="card">
            <textarea
              className="sql-editor"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                  e.preventDefault()
                  runQuery()
                }
              }}
              spellCheck={false}
              aria-label="SQL query"
              rows={8}
            />
            <div className="sql-actions">
              <button type="button" className="btn btn-primary" onClick={runQuery} disabled={running || !query.trim()}>
                {running ? 'Running…' : '▶ Run'}
              </button>
              <span className="muted">
                or press <kbd>Ctrl</kbd> + <kbd>Enter</kbd>
              </span>
            </div>
          </section>

          {error && <ErrorBox error={error} title="Query failed" monospace />}
          {result && <ResultTable result={result} />}
        </div>
      </div>
    </div>
  )
}
