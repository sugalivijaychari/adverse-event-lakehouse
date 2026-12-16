import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatBytes } from '../format.js'
import { Drawer } from './Drawer.jsx'
import { AsyncView } from './Status.jsx'

const FORMAT_LABELS = {
  'message/rfc822': 'Email (.eml)',
  'application/pdf': 'PDF form',
  'application/json': 'JSON',
  'text/plain': 'Plain text',
}

/**
 * Side panel showing a sample exactly as the source system would send it, before it is ingested:
 * the original file (the PDF itself for PDF forms) and the plain text the pipeline will extract from it.
 */
export function SamplePreview({ sample, busy, onIngest, onClose }) {
  const preview = useApi(() => api.samplePreview(sample.name), [sample.name])
  const fileUrl = api.sampleFileUrl(sample.name)

  return (
    <Drawer title={sample.title} subtitle={<span className="mono">{sample.name}</span>} onClose={onClose}>
      <AsyncView state={preview}>
        {(p) => {
          const isPdf = p.content_type === 'application/pdf'
          const showExtracted = isPdf || (p.raw ?? '').trim() !== (p.extracted_text ?? '').trim()
          return (
            <div className="stack">
              <section className="card">
                <div className="preview-meta">
                  <span>
                    <span className="muted">Format</span> {FORMAT_LABELS[p.content_type] ?? p.content_type}
                  </span>
                  <span>
                    <span className="muted">Size</span> {formatBytes(p.size_bytes)}
                  </span>
                  <a href={fileUrl} target="_blank" rel="noreferrer">
                    Open original file ↗
                  </a>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm preview-ingest"
                    onClick={onIngest}
                    disabled={busy}
                  >
                    {busy ? 'Ingesting…' : 'Ingest this sample'}
                  </button>
                </div>
                {sample.note && <p className="muted preview-note">{sample.note}</p>}
              </section>

              <section className="card">
                <h3 className="card-title">{isPdf ? 'Original PDF (as received)' : 'Original file (as received)'}</h3>
                {isPdf ? (
                  <iframe className="pdf-frame" src={fileUrl} title={`${sample.name} (original PDF)`} />
                ) : (
                  <pre className="raw-text">{p.raw}</pre>
                )}
              </section>

              {showExtracted && (
                <section className="card">
                  <h3 className="card-title">Text the pipeline reads (lands in Bronze)</h3>
                  <p className="muted preview-note">
                    {isPdf
                      ? 'Text extracted from the PDF pages before field extraction.'
                      : 'Email headers (From, To, Date, Subject) plus the decoded body.'}
                  </p>
                  <pre className="raw-text">{p.extracted_text}</pre>
                </section>
              )}
            </div>
          )
        }}
      </AsyncView>
    </Drawer>
  )
}
