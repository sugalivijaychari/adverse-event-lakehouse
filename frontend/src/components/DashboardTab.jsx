import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { formatMonth, formatNumber, humanize } from '../format.js'
import { PageHeader, RefreshButton } from './PageHeader.jsx'
import { AsyncView, EmptyState } from './Status.jsx'
import { LayerDot } from './LayerPill.jsx'
import { ChartCard, Legend } from './charts/ChartParts.jsx'
import { HorizontalBarChart } from './charts/HorizontalBarChart.jsx'
import { ColumnChart } from './charts/ColumnChart.jsx'
import { LayerFunnel } from './charts/LayerFunnel.jsx'
import DatabricksSyncCard from './DatabricksSyncCard.jsx'

// Two series, same colors in both charts: "all cases" vs the "serious" subset.
// (Categorical slots 1 and 2 of the validated chart palette, see styles.css.)
const CASE_SERIES = [
  { key: 'cases', label: 'All cases', color: 'var(--series-1)' },
  { key: 'serious', label: 'Serious', color: 'var(--series-2)' },
]

const percent = (part, whole) => (whole > 0 ? `${Math.round((part / whole) * 100)}%` : '—')

function StatTile({ label, value, note, layer }) {
  return (
    <div className="stat-tile">
      <div className="stat-label">
        {layer && <LayerDot layer={layer} />}
        {label}
      </div>
      <div className="stat-value">{formatNumber(value ?? 0)}</div>
      {note && <div className="stat-note">{note}</div>}
    </div>
  )
}

/** Simple table used as the "Show table" twin of each chart. */
function DataTable({ columns, rows }) {
  return (
    <div className="table-wrap">
      <table className="table table-compact">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={c.numeric ? 'num' : undefined}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => (
                <td key={c.key} className={c.numeric ? 'num' : undefined}>
                  {c.numeric ? formatNumber(row[c.key]) : row[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function DashboardBody({ metrics }) {
  const k = metrics.kpis ?? {}
  const layers = metrics.layer_counts ?? {}

  const funnelSteps = [
    { key: 'bronze', label: 'Bronze', description: 'documents landed', value: layers.bronze, color: 'var(--bronze)' },
    { key: 'silver', label: 'Silver', description: 'validated records', value: layers.silver, color: 'var(--silver)' },
    { key: 'quarantine', label: 'Quarantine', description: 'failed validation', value: layers.quarantine, color: 'var(--quarantine)' },
    { key: 'gold_cases', label: 'Gold', description: 'current cases', value: layers.gold_cases, color: 'var(--gold)' },
    { key: 'gold_versions', label: 'Gold history', description: 'SCD2 versions', value: layers.gold_versions, color: 'var(--gold)' },
  ]

  // Ranked: most cases first
  const productRows = [...(metrics.by_product ?? [])]
    .sort((a, b) => (b.cases ?? 0) - (a.cases ?? 0))
    .map((p) => ({
      id: p.product,
      label: p.product,
      sublabel: p.therapeutic_area,
      values: { cases: p.cases, serious: p.serious },
    }))

  // Chronological
  const monthGroups = [...(metrics.by_month ?? [])]
    .sort((a, b) => String(a.month).localeCompare(String(b.month)))
    .map((m) => ({ id: m.month, label: formatMonth(m.month), values: { cases: m.cases, serious: m.serious } }))

  const outcomes = [...(metrics.by_outcome ?? [])].sort((a, b) => (b.cases ?? 0) - (a.cases ?? 0))
  const outcomeTotal = outcomes.reduce((sum, o) => sum + (o.cases ?? 0), 0)

  return (
    <div className="stack">
      {!k.documents && (
        <EmptyState title="No data yet">Ingest a few samples on the Ingest tab, then refresh this dashboard.</EmptyState>
      )}

      <div className="kpi-row">
        <StatTile label="Documents ingested" value={k.documents} layer="bronze" />
        <StatTile label="Duplicates blocked" value={k.duplicates_blocked} layer="bronze" note="same sha256, not re-processed" />
        <StatTile label="Gold cases" value={k.cases} layer="gold" />
        <StatTile label="Serious cases" value={k.serious_cases} note={k.cases ? `${percent(k.serious_cases ?? 0, k.cases)} of cases` : undefined} />
        <StatTile label="Quarantined" value={k.quarantined} layer="quarantined" />
        <StatTile label="Case versions" value={k.case_versions} layer="gold" note="SCD Type 2 rows" />
      </div>

      <div className="dash-grid">
        <ChartCard
          title="Layer funnel"
          subtitle="Rows in each layer, in pipeline order"
          footer={
            <>
              Silver extraction method: <strong>{formatNumber(k.llm_extractions ?? 0)}</strong> LLM ·{' '}
              <strong>{formatNumber(k.rules_extractions ?? 0)}</strong> rule-based
            </>
          }
          table={
            <DataTable
              columns={[
                { key: 'label', label: 'Layer' },
                { key: 'description', label: 'Meaning' },
                { key: 'value', label: 'Rows', numeric: true },
              ]}
              rows={funnelSteps}
            />
          }
        >
          <LayerFunnel steps={funnelSteps} />
        </ChartCard>

        <ChartCard
          title="Cases by product"
          subtitle="Current Gold cases per suspect drug, with therapeutic area"
          legend={<Legend series={CASE_SERIES} />}
          table={
            productRows.length > 0 && (
              <DataTable
                columns={[
                  { key: 'product', label: 'Product' },
                  { key: 'therapeutic_area', label: 'Therapeutic area' },
                  { key: 'cases', label: 'Cases', numeric: true },
                  { key: 'serious', label: 'Serious', numeric: true },
                ]}
                rows={metrics.by_product}
              />
            )
          }
        >
          {productRows.length > 0 ? (
            <HorizontalBarChart rows={productRows} series={CASE_SERIES} />
          ) : (
            <EmptyState title="No cases yet" />
          )}
        </ChartCard>

        <ChartCard
          title="Cases by month"
          subtitle="Gold cases per month, all vs serious"
          legend={<Legend series={CASE_SERIES} />}
          table={
            monthGroups.length > 0 && (
              <DataTable
                columns={[
                  { key: 'label', label: 'Month' },
                  { key: 'cases', label: 'Cases', numeric: true },
                  { key: 'serious', label: 'Serious', numeric: true },
                ]}
                rows={monthGroups.map((g) => ({ label: g.label, ...g.values }))}
              />
            )
          }
        >
          {monthGroups.length > 0 ? (
            <ColumnChart groups={monthGroups} series={CASE_SERIES} />
          ) : (
            <EmptyState title="No cases yet" />
          )}
        </ChartCard>

        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Outcomes</h3>
              <p className="card-subtitle">Latest reported outcome of each current case</p>
            </div>
          </div>
          {outcomes.length > 0 ? (
            <table className="table table-compact">
              <thead>
                <tr>
                  <th>Outcome</th>
                  <th className="num">Cases</th>
                  <th className="num">Share</th>
                  <th aria-hidden="true" />
                </tr>
              </thead>
              <tbody>
                {outcomes.map((o) => (
                  <tr key={o.outcome ?? 'unknown'}>
                    <td>{humanize(o.outcome ?? 'unknown')}</td>
                    <td className="num">{formatNumber(o.cases)}</td>
                    <td className="num">{percent(o.cases ?? 0, outcomeTotal)}</td>
                    <td className="meter-cell" aria-hidden="true">
                      <span className="meter">
                        <span
                          className="meter-fill"
                          style={{ width: `${outcomeTotal > 0 ? ((o.cases ?? 0) / outcomeTotal) * 100 : 0}%` }}
                        />
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <EmptyState title="No outcomes yet" />
          )}
        </section>
      </div>
    </div>
  )
}

export default function DashboardTab() {
  const metrics = useApi(api.getMetrics)
  return (
    <div>
      <PageHeader title="Dashboard" subtitle="KPIs and breakdowns computed from the Gold layer's views.">
        <RefreshButton onClick={metrics.reload} loading={metrics.loading} />
      </PageHeader>
      <AsyncView state={metrics}>{(m) => <DashboardBody metrics={m} />}</AsyncView>
      <div style={{ marginTop: 24 }}>
        <DatabricksSyncCard />
      </div>
    </div>
  )
}
