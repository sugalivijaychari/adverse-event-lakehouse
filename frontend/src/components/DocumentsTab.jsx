import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatBytes, formatChannel, formatDateTime } from '../format.js'
import { PageHeader, RefreshButton } from './PageHeader.jsx'
import { AsyncView, EmptyState } from './Status.jsx'
import { LayerPill } from './LayerPill.jsx'
import DocumentDetail from './DocumentDetail.jsx'

/** Count documents per layer for the little summary line above the table. */
function countByLayer(rows) {
  const counts = {}
  for (const r of rows) counts[r.layer_status] = (counts[r.layer_status] ?? 0) + 1
  return counts
}

export default function DocumentsTab({ selectedId, onSelect, nav }) {
  const docs = useApi(api.listDocuments)
  const selectedRow = docs.data?.find((d) => d.doc_id === selectedId)

  return (
    <div>
      <PageHeader title="Documents" subtitle="Every file landed in Bronze, and how far it got through the pipeline.">
        <RefreshButton onClick={docs.reload} loading={docs.loading} />
      </PageHeader>

      <AsyncView
        state={docs}
        isEmpty={(rows) => rows.length === 0}
        empty={
          <EmptyState title="No documents yet">Ingest a sample from the Ingest tab to land your first report.</EmptyState>
        }
      >
        {(rows) => {
          const counts = countByLayer(rows)
          return (
            <section className="card card-flush">
              <div className="table-summary">
                <strong>{rows.length}</strong> documents
                {['gold', 'silver', 'quarantined', 'bronze'].map(
                  (layer) =>
                    counts[layer] > 0 && (
                      <span key={layer} className="summary-item">
                        <LayerPill layer={layer} /> {counts[layer]}
                      </span>
                    ),
                )}
                <span className="muted table-hint">Click a row for raw text, extracted fields and events</span>
              </div>
              <div className="table-wrap">
                <table className="table table-clickable">
                  <thead>
                    <tr>
                      <th className="num">Doc</th>
                      <th>File name</th>
                      <th>Channel</th>
                      <th className="num">Size</th>
                      <th>Ingested</th>
                      <th>Layer</th>
                      <th>Case</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((d) => (
                      <tr
                        key={d.doc_id}
                        tabIndex={0}
                        className={d.doc_id === selectedId ? 'selected' : undefined}
                        onClick={() => onSelect(d.doc_id)}
                        onKeyDown={(e) => e.key === 'Enter' && onSelect(d.doc_id)}
                      >
                        <td className="num mono">#{d.doc_id}</td>
                        <td className="mono cell-ellipsis" title={d.file_name}>
                          {d.file_name}
                        </td>
                        <td>{formatChannel(d.source_channel)}</td>
                        <td className="num">{formatBytes(d.size_bytes)}</td>
                        <td className="nowrap">{formatDateTime(d.ingested_at)}</td>
                        <td>
                          <LayerPill layer={d.layer_status} />
                        </td>
                        <td>
                          {d.case_id ? (
                            <button
                              type="button"
                              className="link mono"
                              onClick={(e) => {
                                e.stopPropagation() // don't also open the document
                                nav.openCase(d.case_id)
                              }}
                            >
                              {d.case_id}
                            </button>
                          ) : (
                            <span className="muted">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )
        }}
      </AsyncView>

      {selectedId != null && (
        <DocumentDetail docId={selectedId} listRow={selectedRow} onClose={() => onSelect(null)} nav={nav} />
      )}
    </div>
  )
}
