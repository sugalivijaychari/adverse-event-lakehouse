import { useRef, useState } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatBytes, formatDateTime, formatTime } from '../format.js'
import { PageHeader, RefreshButton } from './PageHeader.jsx'
import { AsyncView, EmptyState, ErrorBox } from './Status.jsx'
import { ResultStatusBadge } from './Badge.jsx'
import { MiniTracker, StageTracker } from './StageTracker.jsx'
import { SamplePreview } from './SamplePreview.jsx'

const ACCEPTED_EXTENSIONS = ['.eml', '.txt', '.pdf', '.json']
const MAX_UPLOAD_BYTES = 10 * 1024 * 1024 // matches nginx client_max_body_size

const SOURCE_CHANNELS = [
  { value: '', label: 'Auto-detect' },
  { value: 'email', label: 'Email' },
  { value: 'call_center', label: 'Call center' },
  { value: 'pdf_form', label: 'PDF form' },
  { value: 'patient_portal', label: 'Patient portal' },
  { value: 'fax', label: 'Fax' },
]

function checkFile(file) {
  const name = file.name.toLowerCase()
  if (!ACCEPTED_EXTENSIONS.some((ext) => name.endsWith(ext))) {
    return `"${file.name}" is not supported. Use ${ACCEPTED_EXTENSIONS.join(', ')}.`
  }
  if (file.size > MAX_UPLOAD_BYTES) return `"${file.name}" is larger than 10 MB.`
  return null
}

/** Drag-and-drop area that also opens the file picker on click / Enter. */
function UploadZone({ disabled, busy, onFile }) {
  const inputRef = useRef(null)
  const [dragOver, setDragOver] = useState(false)

  const openPicker = () => !disabled && inputRef.current?.click()

  return (
    <div
      className={`dropzone${dragOver ? ' is-over' : ''}${disabled ? ' is-disabled' : ''}`}
      role="button"
      tabIndex={0}
      aria-label="Upload a report: drop a file here or press Enter to choose one"
      onClick={openPicker}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          openPicker()
        }
      }}
      onDragOver={(e) => {
        e.preventDefault()
        if (!disabled) setDragOver(true)
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDragOver(false)
        const file = e.dataTransfer.files?.[0]
        if (file && !disabled) onFile(file)
      }}
    >
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPTED_EXTENSIONS.join(',')}
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = '' // allow choosing the same file again (to demo duplicate blocking)
          if (file) onFile(file)
        }}
      />
      <div className="dropzone-icon" aria-hidden="true">
        ⇪
      </div>
      <div className="dropzone-title">{busy ? 'Uploading…' : 'Drop a report here or click to choose'}</div>
      <div className="dropzone-hint">.eml, .txt, .pdf or .json, up to 10 MB</div>
    </div>
  )
}

/** Full Bronze → Silver → Gold view of one PipelineResult. */
function ResultCard({ result, nav }) {
  return (
    <div className="result-card">
      <div className="result-head">
        <div className="result-title">
          <span className="mono">{result.file_name}</span>
          <ResultStatusBadge status={result.status} />
        </div>
        <div className="result-links">
          {result.doc_id != null && (
            <button type="button" className="link" onClick={() => nav.openDocument(result.doc_id)}>
              Document #{result.doc_id}
            </button>
          )}
          {result.case_id && (
            <button type="button" className="link" onClick={() => nav.openCase(result.case_id)}>
              {result.case_id}
              {result.case_version != null && ` v${result.case_version}`}
            </button>
          )}
          <span className="muted">{formatDateTime(result.receivedAt)}</span>
        </div>
      </div>
      <StageTracker stages={result.stages} />
    </div>
  )
}

function ReplaySummary({ summary }) {
  return (
    <div className="replay-summary" role="status">
      <strong>Replay finished:</strong> {summary.replayed ?? 0} documents re-processed from Bronze
      <span className="replay-chips">
        <span className="chip chip-success">{summary.loaded ?? 0} loaded</span>
        <span className="chip chip-danger">{summary.quarantined ?? 0} quarantined</span>
        <span className="chip">{summary.no_change ?? 0} no change</span>
      </span>
    </div>
  )
}

export default function IngestTab({ results, onResult, nav }) {
  const samples = useApi(api.listSamples)
  const [busy, setBusy] = useState(null) // 'upload' | sample name | 'replay' | null
  const [actionError, setActionError] = useState(null)
  const [selectedKey, setSelectedKey] = useState(null) // which recent result is shown in full
  const [sourceChannel, setSourceChannel] = useState('')
  const [replaySummary, setReplaySummary] = useState(null)
  const [previewSample, setPreviewSample] = useState(null) // sample shown in the View panel

  // Shared wrapper for every button that calls the pipeline
  async function run(busyKey, action) {
    setBusy(busyKey)
    setActionError(null)
    try {
      await action()
    } catch (err) {
      setActionError(err.message)
    } finally {
      setBusy(null)
    }
  }

  const ingestSample = (name) =>
    run(name, async () => {
      onResult(await api.ingestSample(name), 'sample')
      setSelectedKey(null) // show the newest result
    })

  const uploadFile = (file) => {
    const problem = checkFile(file)
    if (problem) {
      setActionError(problem)
      return
    }
    run('upload', async () => {
      onResult(await api.uploadDocument(file, sourceChannel), 'upload')
      setSelectedKey(null)
    })
  }

  const replay = () =>
    run('replay', async () => {
      setReplaySummary(await api.replayPipeline())
    })

  const shown = results.find((r) => r.key === selectedKey) ?? results[0]

  return (
    <div>
      <PageHeader
        title="Ingest"
        subtitle="Upload a report or ingest a sample, then watch it move through Bronze, Silver and Gold."
      >
        <button type="button" className="btn" onClick={replay} disabled={busy !== null}>
          {busy === 'replay' ? 'Replaying…' : '⟲ Replay pipeline from Bronze'}
        </button>
      </PageHeader>

      {replaySummary && <ReplaySummary summary={replaySummary} />}
      {actionError && <ErrorBox error={actionError} title="Request failed" />}

      <div className="ingest-grid">
        {/* Left column: inputs */}
        <div className="stack">
          <section className="card">
            <h3 className="card-title">Upload a document</h3>
            <UploadZone disabled={busy !== null} busy={busy === 'upload'} onFile={uploadFile} />
            <label className="inline-field">
              Source channel
              <select value={sourceChannel} onChange={(e) => setSourceChannel(e.target.value)}>
                {SOURCE_CHANNELS.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            </label>
          </section>

          <section className="card">
            <div className="card-header">
              <h3 className="card-title">Sample documents</h3>
              <RefreshButton onClick={samples.reload} loading={samples.loading} />
            </div>
            <AsyncView
              state={samples}
              isEmpty={(rows) => rows.length === 0}
              empty={<EmptyState title="No sample documents found">The backend returned an empty sample list.</EmptyState>}
            >
              {(rows) => (
                <ul className="sample-list">
                  {rows.map((s) => (
                    <li key={s.name} className="sample-row">
                      <div className="sample-info">
                        <div className="sample-title">{s.title}</div>
                        {s.note && <div className="sample-note">{s.note}</div>}
                        <div className="sample-file mono">
                          {s.name}
                          {s.size_bytes != null && <span className="muted"> · {formatBytes(s.size_bytes)}</span>}
                        </div>
                      </div>
                      <div className="sample-actions">
                        <button type="button" className="btn btn-sm" onClick={() => setPreviewSample(s)}>
                          View
                        </button>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => ingestSample(s.name)}
                          disabled={busy !== null}
                        >
                          {busy === s.name ? 'Ingesting…' : 'Ingest'}
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </AsyncView>
          </section>
        </div>

        {/* Right column: results */}
        <div className="stack">
          <section className="card">
            <h3 className="card-title">Pipeline result</h3>
            {shown ? (
              <ResultCard result={shown} nav={nav} />
            ) : (
              <EmptyState title="Nothing ingested yet">
                Ingest a sample or upload a file to see each layer&apos;s status and timing here.
              </EmptyState>
            )}
          </section>

          {results.length > 0 && (
            <section className="card">
              <h3 className="card-title">Recent results</h3>
              <ul className="recent-list">
                {results.map((r) => (
                  <li key={r.key}>
                    <button
                      type="button"
                      className={r.key === shown?.key ? 'recent-row selected' : 'recent-row'}
                      onClick={() => setSelectedKey(r.key)}
                    >
                      <span className="recent-time">{formatTime(r.receivedAt)}</span>
                      <span className="recent-file mono">{r.file_name}</span>
                      <ResultStatusBadge status={r.status} />
                      <span className="recent-case">
                        {r.case_id ? `${r.case_id}${r.case_version != null ? ` v${r.case_version}` : ''}` : '—'}
                      </span>
                      <MiniTracker stages={r.stages} />
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>

      {previewSample && (
        <SamplePreview
          sample={previewSample}
          busy={busy === previewSample.name}
          onIngest={() => {
            const name = previewSample.name
            setPreviewSample(null) // close the panel so the pipeline result is visible
            ingestSample(name)
          }}
          onClose={() => setPreviewSample(null)}
        />
      )}
    </div>
  )
}
