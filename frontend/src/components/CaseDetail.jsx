import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatDateTime } from '../format.js'
import { CASE_ATTRIBUTES, fieldLabel, formatField } from '../fields.js'
import { Drawer } from './Drawer.jsx'
import { AsyncView, EmptyState } from './Status.jsx'
import { Badge, SeriousBadge } from './Badge.jsx'

/** Labeled grid of case attributes; fields in `changed` are highlighted. */
function AttributeGrid({ record, changed = new Set(), compact = false }) {
  return (
    <dl className={compact ? 'field-grid compact' : 'field-grid'}>
      {CASE_ATTRIBUTES.map((key) => (
        <div key={key} className={changed.has(key) ? 'field changed' : 'field'}>
          <dt>{fieldLabel(key)}</dt>
          <dd>{formatField(key, record[key])}</dd>
        </div>
      ))}
    </dl>
  )
}

function DocLink({ docId, nav }) {
  return (
    <button type="button" className="link mono" onClick={() => nav.openDocument(docId)}>
      #{docId}
    </button>
  )
}

function CurrentRecord({ current, nav }) {
  return (
    <section className="card">
      <div className="card-header">
        <h3 className="card-title">Current record</h3>
        <span className="muted">
          v{current.version} · last updated {formatDateTime(current.last_updated)}
        </span>
      </div>
      <div className="case-headline">
        <div>
          <div className="case-drug">{current.suspect_drug ?? '—'}</div>
          <div className="muted">
            {[current.drug_generic, current.therapeutic_area].filter(Boolean).join(' · ') || '—'}
          </div>
        </div>
        <div>
          <div className="case-event">{current.event_pt ?? '—'}</div>
          {current.event_verbatim && <div className="muted">“{current.event_verbatim}”</div>}
        </div>
        <SeriousBadge isSerious={current.is_serious} criteria={current.seriousness_criteria} />
      </div>
      <AttributeGrid record={current} />
      {current.source_doc_ids?.length > 0 && (
        <p className="card-foot">
          <span className="meta-label">Source documents</span>{' '}
          {current.source_doc_ids.map((id) => (
            <DocLink key={id} docId={id} nav={nav} />
          ))}
        </p>
      )}
    </section>
  )
}

/** One SCD2 row: validity window, what changed vs the previous version, and all attribute values. */
function VersionItem({ version, previous, nav }) {
  // Version 1 is the initial insert: nothing "changed" yet.
  const changed = previous ? new Set(version.changed_fields ?? []) : new Set()

  return (
    <li className={version.is_current ? 'version-item is-current' : 'version-item'}>
      <span className="version-marker">v{version.version}</span>
      <div className="version-content">
        <div className="version-head">
          {version.is_current ? <Badge tone="success">Current</Badge> : <Badge tone="neutral">Superseded</Badge>}
          <span className="version-validity">
            {formatDateTime(version.valid_from)} → {version.valid_to ? formatDateTime(version.valid_to) : 'current'}
          </span>
          {version.source_doc_id != null && (
            <span className="muted">
              from document <DocLink docId={version.source_doc_id} nav={nav} />
            </span>
          )}
        </div>

        {!previous ? (
          <p className="version-note">Initial report: case created.</p>
        ) : changed.size === 0 ? (
          <p className="version-note">No attribute changes recorded.</p>
        ) : (
          <ul className="change-list">
            {[...changed].map((field) => (
              <li key={field}>
                <span className="chip chip-change">{fieldLabel(field)}</span>
                <span className="change-old">{formatField(field, previous[field])}</span>
                <span aria-hidden="true">→</span>
                <span className="change-new">{formatField(field, version[field])}</span>
              </li>
            ))}
          </ul>
        )}

        <AttributeGrid record={version} changed={changed} compact />
      </div>
    </li>
  )
}

function CaseBody({ detail, nav }) {
  const history = detail.history ?? []
  return (
    <div className="stack">
      {detail.current && <CurrentRecord current={detail.current} nav={nav} />}

      <section className="card">
        <div className="card-header">
          <h3 className="card-title">Version history (SCD Type 2)</h3>
          <span className="muted">
            {history.length} {history.length === 1 ? 'version' : 'versions'}
          </span>
        </div>
        <p className="card-intro">
          A follow-up report closes the previous row (sets <code>valid_to</code>) and inserts a new current row.
          Changed attributes are highlighted.
        </p>
        {history.length === 0 ? (
          <EmptyState title="No history rows returned" />
        ) : (
          <ol className="version-timeline">
            {history.map((v, i) => (
              <VersionItem key={v.version} version={v} previous={history[i - 1]} nav={nav} />
            ))}
          </ol>
        )}
      </section>
    </div>
  )
}

export default function CaseDetail({ caseId, onClose, nav }) {
  const detail = useApi(() => api.getCase(caseId), [caseId])
  return (
    <Drawer title={`Case ${caseId}`} subtitle="Gold case record and its full version history" onClose={onClose}>
      <AsyncView state={detail}>{(d) => <CaseBody detail={d} nav={nav} />}</AsyncView>
    </Drawer>
  )
}
