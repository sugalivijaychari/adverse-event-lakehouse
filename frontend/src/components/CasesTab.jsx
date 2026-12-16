import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatDateTime, formatPatient, humanize } from '../format.js'
import { PageHeader, RefreshButton } from './PageHeader.jsx'
import { AsyncView, EmptyState } from './Status.jsx'
import { SeriousBadge } from './Badge.jsx'
import CaseDetail from './CaseDetail.jsx'

export default function CasesTab({ selectedId, onSelect, nav }) {
  const cases = useApi(api.listCases)

  return (
    <div>
      <PageHeader
        title="Cases (Gold)"
        subtitle="Current version of every adverse-event case. Follow-up reports create new versions (SCD Type 2)."
      >
        <RefreshButton onClick={cases.reload} loading={cases.loading} />
      </PageHeader>

      <AsyncView
        state={cases}
        isEmpty={(rows) => rows.length === 0}
        empty={
          <EmptyState title="No cases yet">
            Ingest a sample from the Ingest tab: a valid report creates a Gold case.
          </EmptyState>
        }
      >
        {(rows) => (
          <section className="card card-flush">
            <div className="table-summary">
              <strong>{rows.length}</strong> cases
              <span className="summary-item">
                <strong>{rows.filter((c) => c.is_serious).length}</strong> serious
              </span>
              <span className="summary-item">
                <strong>{rows.filter((c) => c.version > 1).length}</strong> with follow-ups
              </span>
              <span className="muted table-hint">Click a row for the version history</span>
            </div>
            <div className="table-wrap">
              <table className="table table-clickable">
                <thead>
                  <tr>
                    <th>Case</th>
                    <th className="num">Version</th>
                    <th>Suspect drug</th>
                    <th>Event</th>
                    <th>Seriousness</th>
                    <th>Outcome</th>
                    <th>Patient</th>
                    <th>Reporter</th>
                    <th>Last updated</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((c) => (
                    <tr
                      key={c.case_id}
                      tabIndex={0}
                      className={c.case_id === selectedId ? 'selected' : undefined}
                      onClick={() => onSelect(c.case_id)}
                      onKeyDown={(e) => e.key === 'Enter' && onSelect(c.case_id)}
                    >
                      <td className="mono nowrap">{c.case_id}</td>
                      <td className="num">
                        <span className={c.version > 1 ? 'version-tag multi' : 'version-tag'}>v{c.version}</span>
                      </td>
                      <td>
                        <div>{c.suspect_drug ?? '—'}</div>
                        {c.drug_generic && <div className="cell-sub">{c.drug_generic}</div>}
                      </td>
                      <td>
                        <div>{c.event_pt ?? '—'}</div>
                        {c.event_verbatim && c.event_verbatim !== c.event_pt && (
                          <div className="cell-sub cell-ellipsis" title={c.event_verbatim}>
                            “{c.event_verbatim}”
                          </div>
                        )}
                      </td>
                      <td>
                        <SeriousBadge isSerious={c.is_serious} criteria={c.seriousness_criteria} />
                      </td>
                      <td>{humanize(c.outcome)}</td>
                      <td className="nowrap">{formatPatient(c.patient_initials, c.patient_age, c.patient_sex)}</td>
                      <td>{humanize(c.reporter_type)}</td>
                      <td className="nowrap">{formatDateTime(c.last_updated)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </AsyncView>

      {selectedId && <CaseDetail caseId={selectedId} onClose={() => onSelect(null)} nav={nav} />}
    </div>
  )
}
