import { PageHeader } from './PageHeader.jsx'

// Static explainer: no API calls. Each box is one hop in the data flow.
const FLOW = [
  {
    key: 'sources',
    title: 'Sources',
    tagline: 'Unstructured reports',
    items: ['Email (.eml)', 'Call-center notes (.txt)', 'PDF forms (.pdf)', 'Upload API or sample files'],
  },
  {
    key: 'bronze',
    title: 'Bronze',
    tagline: 'Raw & immutable',
    items: [
      'Original file + text landed as-is',
      'sha256 content hash: re-uploads are blocked as duplicates',
      'Never updated, so it can always be replayed',
    ],
  },
  {
    key: 'silver',
    title: 'Silver',
    tagline: 'Extract · validate · normalize',
    items: [
      'Extract fields with Claude (structured output), rules as fallback',
      'Validate ICH E2D minimum criteria: patient, reporter, suspect drug, adverse event',
      'Normalize drug names and event terms',
      'Failures go to Quarantine',
    ],
  },
  {
    key: 'gold',
    title: 'Gold',
    tagline: 'Case of record (PostgreSQL)',
    items: [
      'SCD Type 2 case history (valid_from / valid_to)',
      'Current case table kept in sync via MERGE',
      'dim_product with therapeutic area',
      'KPI views for the dashboard',
    ],
  },
  {
    key: 'consumers',
    title: 'Consumers',
    tagline: 'Who reads Gold',
    items: ['This React UI', 'Ad-hoc SQL (read-only)', 'CDC feed: /api/changes', 'Databricks / downstream lakehouse'],
  },
]

const RELIABILITY = [
  'Idempotent ingest: the content hash makes re-sending the same file a no-op',
  'Bronze replay: re-run Silver and Gold from raw data after a rule or model change',
  'Quarantine instead of drop: invalid reports are kept with their reasons',
  'Transactional Silver + Gold writes: a case is never half-updated',
  'LLM circuit breaker: after repeated failures, extraction falls back to rules',
  'LLM answers cached by content hash: a replay gives the same result and is not billed again',
  'Audit trail: every stage writes an event with status and duration',
]

const CDC = [
  'Follow-up reports carry the same case ID and update the existing case',
  'SCD Type 2 keeps every version: the old row is closed (valid_to), a new current row is added',
  'Each version records which fields changed and which document caused it',
  'Watermark-based change feed (/api/changes) lets downstream consumers pull only what changed since their last read',
]

function FlowBox({ box }) {
  return (
    <section className={`flow-box flow-${box.key}`}>
      <header>
        <h3>{box.title}</h3>
        <p>{box.tagline}</p>
      </header>
      <ul>
        {box.items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </section>
  )
}

export default function ArchitectureTab() {
  return (
    <div>
      <PageHeader
        title="Architecture"
        subtitle="Medallion pipeline for adverse-event intake: raw reports become validated, versioned case records."
      />

      {/* 5-column grid: the boxes fill row 1; Quarantine sits in row 2 under Silver. */}
      <div className="flow" aria-label="Data flow from sources to consumers">
        {FLOW.map((box, i) => (
          <div className="flow-step" key={box.key}>
            <FlowBox box={box} />
            {i < FLOW.length - 1 && (
              <div className="flow-arrow" aria-hidden="true">
                →
              </div>
            )}
          </div>
        ))}

        <div className="flow-branch">
          <div className="flow-down">
            <span aria-hidden="true">↓</span> failed validation
          </div>
          <FlowBox
            box={{
              key: 'quarantine',
              title: 'Quarantine',
              tagline: 'Rejected, not dropped',
              items: ['Reasons recorded per document', 'Fix rules, then replay from Bronze'],
            }}
          />
        </div>
      </div>

      <div className="arch-cards">
        <section className="card">
          <h3 className="card-title">Reliability</h3>
          <ul className="check-list">
            {RELIABILITY.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </section>
        <section className="card">
          <h3 className="card-title">CDC (change data capture)</h3>
          <ul className="check-list">
            {CDC.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  )
}
