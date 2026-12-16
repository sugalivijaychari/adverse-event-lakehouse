import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatBytes, formatChannel, formatDateTime, humanize } from '../format.js'
import { HIGHLIGHT_FIELDS, SILVER_FIELDS, fieldLabel, formatField } from '../fields.js'
import { Drawer } from './Drawer.jsx'
import { AsyncView, EmptyState } from './Status.jsx'
import { LayerDot, LayerPill } from './LayerPill.jsx'
import { MethodBadge, StageStatusBadge } from './Badge.jsx'
import { HighlightedText, findHighlights } from './HighlightedText.jsx'

function deriveLayer(doc) {
  if (doc.quarantine) return 'quarantined'
  if (doc.silver) return 'silver'
  return 'bronze'
}

function RawTextPanel({ text, values }) {
  const terms = HIGHLIGHT_FIELDS.map((field) => ({ field, value: values?.[field] }))
  // Legend lists only the fields that were actually found in the text
  const found = new Set(findHighlights(text ?? '', terms).map((m) => m.field))

  return (
    <section className="card">
      <div className="card-header">
        <h3 className="card-title">Raw text (Bronze)</h3>
      </div>
      {found.size > 0 && (
        <div className="hl-legend" aria-label="Highlight legend">
          {HIGHLIGHT_FIELDS.filter((f) => found.has(f)).map((f) => (
            <span key={f} className={`hl hl-${f}`}>
              {fieldLabel(f)}
            </span>
          ))}
        </div>
      )}
      <pre className="raw-text">
        <HighlightedText text={text} terms={terms} />
      </pre>
    </section>
  )
}

function FieldGrid({ values }) {
  return (
    <dl className="field-grid">
      {SILVER_FIELDS.map((key) => (
        <div key={key} className="field">
          <dt>
            {HIGHLIGHT_FIELDS.includes(key) && values[key] && <span className={`hl-swatch hl-${key}`} aria-hidden="true" />}
            {fieldLabel(key)}
          </dt>
          <dd>{formatField(key, values[key])}</dd>
        </div>
      ))}
    </dl>
  )
}

function ExtractedPanel({ doc }) {
  const { silver, quarantine } = doc
  return (
    <div className="stack">
      {quarantine && (
        <div className="quarantine-box" role="alert">
          <strong>Quarantined</strong>
          {quarantine.quarantined_at && <span className="muted"> · {formatDateTime(quarantine.quarantined_at)}</span>}
          <ul>
            {(quarantine.reasons ?? []).map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </div>
      )}

      <section className="card">
        <div className="card-header">
          <h3 className="card-title">{silver ? 'Extracted fields (Silver)' : 'Extracted values (rejected)'}</h3>
          {silver && (
            <span className="extraction-meta">
              <MethodBadge method={silver.extraction_method} />
              {silver.extraction_confidence != null && (
                <span>{Math.round(silver.extraction_confidence * 100)}% confidence</span>
              )}
            </span>
          )}
        </div>
        {silver || quarantine?.extracted ? (
          <FieldGrid values={silver ?? quarantine.extracted} />
        ) : (
          <EmptyState title="No extracted fields">This document has not been processed past Bronze.</EmptyState>
        )}
        {silver?.processed_at && <p className="card-foot muted">Processed {formatDateTime(silver.processed_at)}</p>}
      </section>
    </div>
  )
}

function EventsTimeline({ events }) {
  if (!events?.length) return <EmptyState title="No pipeline events recorded" />
  return (
    <ol className="timeline">
      {events.map((e, i) => (
        <li key={i} className="timeline-item">
          <span className="timeline-marker">
            <LayerDot layer={e.stage} />
          </span>
          <div className="timeline-content">
            <div className="timeline-head">
              <strong>{humanize(e.stage)}</strong>
              <StageStatusBadge status={e.status} />
              {e.duration_ms != null && <span className="muted">{e.duration_ms} ms</span>}
              <span className="timeline-time muted">{formatDateTime(e.created_at)}</span>
            </div>
            {e.message && <div className="timeline-message">{e.message}</div>}
          </div>
        </li>
      ))}
    </ol>
  )
}

function DocumentBody({ doc, layer, nav }) {
  const caseId = doc.silver?.case_id
  return (
    <div className="stack">
      <div className="meta-row">
        <LayerPill layer={layer} />
        <span>
          <span className="meta-label">Channel</span> {formatChannel(doc.source_channel)}
        </span>
        <span>
          <span className="meta-label">Size</span> {formatBytes(doc.size_bytes)}
        </span>
        <span>
          <span className="meta-label">Ingested</span> {formatDateTime(doc.ingested_at)}
        </span>
        <span title={doc.sha256}>
          <span className="meta-label">sha256</span> <span className="mono">{doc.sha256?.slice(0, 16)}…</span>
        </span>
        {caseId && (
          <button type="button" className="link mono" onClick={() => nav.openCase(caseId)}>
            Open case {caseId} →
          </button>
        )}
      </div>

      <div className="doc-grid">
        <RawTextPanel text={doc.raw_text} values={doc.silver ?? doc.quarantine?.extracted} />
        <ExtractedPanel doc={doc} />
      </div>

      <section className="card">
        <h3 className="card-title">Pipeline events</h3>
        <EventsTimeline events={doc.events} />
      </section>
    </div>
  )
}

/** Drawer with everything known about one document: Bronze text, Silver fields, quarantine reasons, events. */
export default function DocumentDetail({ docId, listRow, onClose, nav }) {
  const doc = useApi(() => api.getDocument(docId), [docId])
  const fileName = listRow?.file_name ?? doc.data?.file_name

  return (
    <Drawer title={`Document #${docId}`} subtitle={fileName && <span className="mono">{fileName}</span>} onClose={onClose}>
      <AsyncView state={doc}>
        {(d) => <DocumentBody doc={d} layer={listRow?.layer_status ?? deriveLayer(d)} nav={nav} />}
      </AsyncView>
    </Drawer>
  )
}
