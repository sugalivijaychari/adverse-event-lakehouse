// Slides 13-15: how the project maps to the role, what production would add, and the close.
import { Mark } from '../diagram.jsx'
import { Slide } from '../Slide.jsx'

const SKILLS = [
  ['Databricks', 'Notebook: Auto Loader, MERGE, Change Data Feed, time travel. Lakeflow pipeline. App → Delta sync.'],
  ['Data pipelines', 'Bronze → Silver → Gold, with quarantine and deterministic replay from Bronze.'],
  ['CDC & reliability', 'SCD Type 2 versions, a CDC feed, idempotent writes, watermark sync, a circuit breaker.'],
  ['SQL & warehousing', 'MERGE, window functions, a product dimension, views, a read-only analyst role.'],
  ['Python · FastAPI · Django', 'A typed FastAPI service. Django with its admin would suit a case-review portal.'],
  ['PostgreSQL', 'Four schemas, transactions per report, a partial unique index for one current version.'],
  ['React', 'This UI: ingest with previews, cases, quarantine, dashboard, SQL console, this deck.'],
  ['Medallion architecture', 'The same layers twice: as PostgreSQL schemas and as Delta tables.'],
]

export function RoleSlide() {
  return (
    <Slide section="The role" title="Where each skill in the role shows up" caption="Built on synthetic data, to make the job description concrete.">
      <div className="dk-cards" style={{ gridTemplateColumns: '1fr 1fr' }}>
        {SKILLS.map(([skill, evidence]) => (
          <div key={skill} className="dk-card" style={{ borderLeft: '4px solid #0f766e' }}>
            <div className="dk-card-title">{skill}</div>
            <div className="dk-card-sub">{evidence}</div>
          </div>
        ))}
      </div>
    </Slide>
  )
}

const NEXT = [
  'Land files in S3 and ingest them with Auto Loader',
  'Log-based CDC from source systems (Debezium or AWS DMS)',
  'Unity Catalog: lineage, and masking of patient data',
  'MedDRA coding, and E2B(R3) submission to regulators',
  'Human review of AI extractions, and a larger evaluation set',
  'RDS or Aurora, ECS, Terraform, monitoring and alerts',
  'GxP validation: 21 CFR Part 11 audit trail and e-signatures',
]
const LIMITS = [
  'The rules extractor is tuned to the synthetic samples',
  'Every serious case gets the 15-day clock; the real rule is serious and unexpected',
  'No sign-in on the demo, and an admin token for reset',
  'One EC2 host, and no database backups yet',
]

export function ProductionSlide() {
  return (
    <Slide section="Next steps" title="What production would add, and today's limits">
      <div style={{ display: 'grid', gridTemplateColumns: '1.35fr 1fr', gap: 24 }}>
        <div className="dk-card" style={{ padding: '20px 24px' }}>
          <div className="dk-section">Production would add</div>
          <ul className="dk-list" style={{ fontSize: 18, color: '#1e293b' }}>
            {NEXT.map((item) => (
              <li key={item} style={{ marginTop: 11 }}>
                {item}
              </li>
            ))}
          </ul>
        </div>
        <div className="dk-card" style={{ padding: '20px 24px', borderColor: '#f3c9b0', background: '#fffaf6' }}>
          <div className="dk-section" style={{ color: '#c2410c' }}>
            Honest limits today
          </div>
          <ul className="dk-list" style={{ fontSize: 18, color: '#1e293b' }}>
            {LIMITS.map((item) => (
              <li key={item} style={{ marginTop: 11 }}>
                {item}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Slide>
  )
}

const DEMO_PATH = [
  ['View a raw report', 'then ingest it and watch Bronze, Silver, Gold'],
  ['Upload a follow-up', 'the case gets version 2; version 1 is kept'],
  ['Break a rule', 'quarantine with reasons, then replay from Bronze'],
  ['Open the dashboard', 'and sync Gold to Databricks Delta'],
]

export function ClosingSlide() {
  return (
    <section className="dk-dark">
      <div className="dk-brand">
        <Mark size={32} />
        Adverse Event Intake Lakehouse
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 470px', gap: 48, alignItems: 'center' }}>
        <div>
          <div className="dk-eyebrow">Try it</div>
          <h1 className="dk-hero" style={{ fontSize: 50 }}>
            ae-lakehouse.vijay.one
          </h1>
          <p className="dk-lede">
            The live app, with this deck at <span className="dk-mono">#/deck</span> and an 8-minute{' '}
            <a className="dk-mono dk-link" href="#/video">
              demo video
            </a>{' '}
            at <span className="dk-mono">#/video</span>. The code is on GitHub:{' '}
            <a
              className="dk-mono dk-link"
              href="https://github.com/sugalivijaychari/adverse-event-lakehouse/tree/develop"
              target="_blank"
              rel="noreferrer"
            >
              github.com/sugalivijaychari/adverse-event-lakehouse
            </a>
            , branch <span className="dk-mono">develop</span>.
          </p>
        </div>
        <div className="dk-glass" style={{ padding: '22px 24px' }}>
          <div style={{ fontSize: 12.5, fontWeight: 650, letterSpacing: '0.1em', textTransform: 'uppercase', color: '#94a3b8' }}>
            A five-minute path
          </div>
          {DEMO_PATH.map(([step, detail], i) => (
            <div key={step} style={{ display: 'flex', gap: 14, marginTop: 16 }}>
              <span
                style={{
                  flex: '0 0 28px',
                  height: 28,
                  borderRadius: 14,
                  background: '#5eead4',
                  color: '#0f1f2e',
                  fontWeight: 700,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                {i + 1}
              </span>
              <div>
                <div style={{ fontSize: 18, fontWeight: 650 }}>{step}</div>
                <div style={{ fontSize: 15, color: '#cbd5e1', marginTop: 2 }}>{detail}</div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between' }}>
        <div style={{ fontSize: 30, fontWeight: 650 }}>Thank you. Questions?</div>
        <div style={{ fontSize: 16, color: '#94a3b8' }}>Built by Vijay Sugali</div>
      </div>
    </section>
  )
}
