import { Fragment, useState } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatDateTime } from '../format.js'
import { PageHeader, RefreshButton } from './PageHeader.jsx'
import { AsyncView, EmptyState } from './Status.jsx'

export default function QuarantineTab({ nav }) {
  const items = useApi(api.listQuarantine)
  const [expanded, setExpanded] = useState(() => new Set()) // doc_ids whose JSON is open

  const toggle = (docId) =>
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(docId)) next.delete(docId)
      else next.add(docId)
      return next
    })

  return (
    <div>
      <PageHeader
        title="Quarantine"
        subtitle="Reports that failed Silver validation. They are kept with their reasons, never silently dropped."
      >
        <RefreshButton onClick={items.reload} loading={items.loading} />
      </PageHeader>

      <AsyncView
        state={items}
        isEmpty={(rows) => rows.length === 0}
        empty={
          <EmptyState title="Quarantine is empty">
            Every ingested report passed validation. Try a sample marked as incomplete on the Ingest tab.
          </EmptyState>
        }
      >
        {(rows) => (
          <section className="card card-flush">
            <div className="table-summary">
              <strong>{rows.length}</strong> quarantined documents
            </div>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th className="num">Doc</th>
                    <th>File name</th>
                    <th>Reasons</th>
                    <th>Quarantined</th>
                    <th>Extracted</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((q) => {
                    const isOpen = expanded.has(q.doc_id)
                    return (
                      <Fragment key={q.doc_id}>
                        <tr>
                          <td className="num">
                            <button type="button" className="link mono" onClick={() => nav.openDocument(q.doc_id)}>
                              #{q.doc_id}
                            </button>
                          </td>
                          <td className="mono">{q.file_name}</td>
                          <td>
                            <ul className="reason-list">
                              {(q.reasons ?? []).map((r) => (
                                <li key={r}>{r}</li>
                              ))}
                            </ul>
                          </td>
                          <td className="nowrap">{formatDateTime(q.quarantined_at)}</td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-sm"
                              aria-expanded={isOpen}
                              onClick={() => toggle(q.doc_id)}
                            >
                              {isOpen ? '▾ Hide JSON' : '▸ Show JSON'}
                            </button>
                          </td>
                        </tr>
                        {isOpen && (
                          <tr className="json-row">
                            <td colSpan={5}>
                              <pre className="json-view">{JSON.stringify(q.extracted ?? {}, null, 2)}</pre>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </AsyncView>
    </div>
  )
}
