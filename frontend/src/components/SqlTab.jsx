import { useState } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatNumber } from '../format.js'
import { PageHeader, RefreshButton } from './PageHeader.jsx'
import { AsyncView, EmptyState, ErrorBox } from './Status.jsx'
import { RichText } from './RichText.jsx'

const DEFAULT_QUERY = 'SELECT 1 AS hello;'

const ASK_SUGGESTIONS = [
  'Which product has the most serious cases?',
  'Show every version of case AE-2026-0143',
  'How many tables and columns are in each schema?',
  'Which serious cases must be reported soonest?',
]

/** Plain-English question -> Claude writes and runs read-only SQL -> answer + the query. */
function AskCard({ onAnswer }) {
  const usage = useApi(api.assistantUsage)
  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)
  const [answer, setAnswer] = useState(null)
  const [error, setError] = useState(null)
  const [left, setLeft] = useState(null)

  const info = usage.data
  if (info && !info.enabled) return null
  const limit = info?.limit ?? 20
  const remaining = left ?? info?.remaining?.sql

  async function ask(text) {
    const q = (text ?? question).trim()
    if (!q || asking) return
    setQuestion(q)
    setAsking(true)
    setError(null)
    setAnswer(null)
    try {
      const res = await api.askSql(q)
      setAnswer(res)
      setLeft(res.remaining)
      onAnswer(res)
    } catch (err) {
      setError(err.message)
      if (err.status === 429) setLeft(0)
    } finally {
      setAsking(false)
    }
  }

  const failed = answer ? answer.queries.filter((x) => x.error).length : 0
  return (
    <section className="card ask-card">
      <div className="card-header">
        <div>
          <h3 className="card-title">✨ Ask in plain English</h3>
          <p className="card-subtitle">
            Claude writes the SQL, runs it read-only and answers. The query lands in the editor below.
          </p>
        </div>
        {remaining != null && (
          <span className={remaining > 0 ? 'ask-quota' : 'ask-quota ask-quota-out'}>
            {remaining} of {limit} questions left
          </span>
        )}
      </div>
      <form
        className="ask-row"
        onSubmit={(e) => {
          e.preventDefault()
          ask()
        }}
      >
        <input
          className="ask-input"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. How many cases became serious after a follow-up?"
          maxLength={1000}
          aria-label="Question about the data"
          disabled={remaining === 0}
        />
        <button type="submit" className="btn btn-primary" disabled={asking || !question.trim() || remaining === 0}>
          {asking ? 'Thinking…' : 'Ask'}
        </button>
      </form>
      {!answer && !asking && (
        <div className="ask-chips">
          {ASK_SUGGESTIONS.map((s) => (
            <button key={s} type="button" className="chip" onClick={() => ask(s)} disabled={remaining === 0}>
              {s}
            </button>
          ))}
        </div>
      )}
      {asking && <p className="ask-status muted">Claude is writing and running the query…</p>}
      {error && <ErrorBox error={error} title="Could not answer" />}
      {answer && (
        <div className="ask-answer">
          <RichText text={answer.answer} />
          <p className="ask-meta">
            Claude · {(answer.latency_ms / 1000).toFixed(1)} s · {answer.queries.length}{' '}
            {answer.queries.length === 1 ? 'query' : 'queries'} run
            {failed > 0 && ` (fixed ${failed} that failed)`}
            {answer.sql ? ' · the query is in the editor below' : ''}
          </p>
        </div>
      )}
    </section>
  )
}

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
        subtitle="Read-only SQL against the lakehouse tables in PostgreSQL. Ask in plain English, pick an example or write your own."
      />

      <AskCard
        onAnswer={(res) => {
          if (res.sql) setQuery(res.sql)
          setResult(res.result ?? null)
          setError(null)
        }}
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
