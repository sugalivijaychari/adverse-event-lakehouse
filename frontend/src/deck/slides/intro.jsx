// Slides 1-4: what the project is, the problem, the medallion idea, and the system's parts.
import { Canvas, Mark, Node, Tag, Wire, Wires, Zone } from '../diagram.jsx'
import { Slide } from '../Slide.jsx'

const BUILT_WITH = ['Python', 'FastAPI', 'PostgreSQL', 'React', 'Databricks', 'Delta Lake', 'AWS']

// The raw report drawn as bars; the coloured ones are the values extraction finds.
const RAW_LINES = [
  [[58], [30, '#5eead4']],
  [[92]],
  [[24, '#c4b5fd'], [60]],
  [[40], [44, '#93c5fd']],
  [[86]],
  [[30], [52, '#fca5a5']],
  [[70]],
  [[50], [28, '#5eead4']],
  [[78]],
]
const RECORD = [
  ['Case', 'AE-2026-0142'],
  ['Drug', 'Cardiolix'],
  ['Event', 'GI haemorrhage'],
  ['Serious', 'Hospitalisation'],
  ['Version', 'v2 · current'],
]

export function TitleSlide() {
  return (
    <section className="dk-dark">
      <div className="dk-brand">
        <Mark size={32} />
        Adverse Event Intake Lakehouse
      </div>

      <div style={{ maxWidth: 610 }}>
        <div className="dk-eyebrow">Project walkthrough · Data engineering</div>
        <h1 className="dk-hero">
          Messy safety reports in.
          <br />
          Audited cases out.
        </h1>
        <p className="dk-lede">
          A medallion pipeline that turns emails, call-centre notes and PDF forms about side effects into validated,
          versioned cases in PostgreSQL, and syncs them to Databricks Delta.
        </p>
      </div>

      {/* The idea as a picture: free text on the left becomes a structured, versioned record. */}
      <div style={{ position: 'absolute', right: 64, top: 150, width: 500, height: 380 }}>
        <div className="dk-glass" style={{ position: 'absolute', left: 0, top: 20, width: 240, height: 330, padding: 20 }}>
          <div style={{ fontSize: 12.5, fontWeight: 650, letterSpacing: '0.1em', textTransform: 'uppercase', color: '#94a3b8' }}>
            Raw email · Bronze
          </div>
          <div style={{ marginTop: 16, display: 'grid', gap: 15 }}>
            {RAW_LINES.map((line, i) => (
              <div key={i} style={{ display: 'flex', gap: 6 }}>
                {line.map(([width, colour], j) => (
                  <div key={j} style={{ width: `${width}%`, height: 9, borderRadius: 9, background: colour ?? 'rgba(255,255,255,0.22)' }} />
                ))}
              </div>
            ))}
          </div>
        </div>
        <svg style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', overflow: 'visible' }}>
          <path d="M244,185 L284,185" stroke="#5eead4" strokeWidth={2} />
          <polygon points="294,185 283,179.5 283,190.5" fill="#5eead4" />
        </svg>
        <div style={{ position: 'absolute', left: 300, top: 40, width: 200, height: 290, padding: '18px 18px', borderRadius: 12, background: '#fff', color: '#0f1f2e' }}>
          <div style={{ fontSize: 12, fontWeight: 650, letterSpacing: '0.1em', textTransform: 'uppercase', color: '#b38b12' }}>
            Gold case
          </div>
          <div style={{ marginTop: 10, display: 'grid', gap: 9 }}>
            {RECORD.map(([name, value]) => (
              <div key={name}>
                <div style={{ fontSize: 11.5, color: '#64748b' }}>{name}</div>
                <div style={{ fontSize: 15, fontWeight: 600 }}>{value}</div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between' }}>
        <div className="dk-chips">
          {BUILT_WITH.map((item) => (
            <span key={item} className="dk-chip">
              {item}
            </span>
          ))}
        </div>
        <div style={{ fontSize: 16, color: '#94a3b8' }}>Built by Vijay Sugali</div>
      </div>
    </section>
  )
}

const RULES = [
  {
    asks: '“My patient had a GI bleed after starting Cardiolix.” (physician email)',
    rule: 'Capture every report',
    means: 'in any format, even when incomplete',
    must: 'Keep the raw report, forever',
    how: 'append-only Bronze, replayable',
    tone: 'bronze',
  },
  {
    asks: '“My mother has a rash, not sure which medicine.” (family email)',
    rule: 'A valid case needs four facts',
    means: 'patient, reporter, suspect drug, adverse event (ICH E2D)',
    must: 'Reject with a reason, never drop',
    how: 'quarantine, fixed and replayed later',
    tone: 'alert',
  },
  {
    asks: '“She was admitted to hospital yesterday.” (follow-up call)',
    rule: 'Serious cases have a deadline',
    means: '15 calendar days to report to the regulator',
    must: 'Version every change',
    how: 'SCD Type 2 history and a regulatory clock',
    tone: 'gold',
  },
]

export function ProblemSlide() {
  return (
    <Slide
      section="The problem"
      title="Safety reports arrive as free text, under strict rules"
      caption="A one-off script breaks all three: it overwrites, it drops what it cannot parse, and it cannot say what was known when."
    >
      <Canvas height={410}>
        <Wires>
          {RULES.map((r, column) => {
            const middle = column * 400 + 176
            return (
              <g key={r.rule}>
                <Wire points={[[middle, 110], [middle, 140]]} />
                <Wire points={[[middle, 270], [middle, 300]]} />
              </g>
            )
          })}
        </Wires>
        {RULES.map((r, column) => {
          const left = column * 400
          return (
            <div key={r.rule}>
              <Node at={[left, 0]} size={[352, 110]} tone="outside" kicker="A report says">
                <div style={{ fontSize: 17, lineHeight: 1.35, color: '#334155' }}>{r.asks}</div>
              </Node>
              <Node at={[left, 140]} size={[352, 130]} kicker={`Rule ${column + 1}`} title={r.rule} sub={r.means} />
              <Node at={[left, 300]} size={[352, 110]} tone={r.tone} kicker="So the pipeline must" title={r.must} sub={r.how} />
            </div>
          )
        })}
      </Canvas>
    </Slide>
  )
}

function Column({ at, tone, kicker, title, items, height = 262, width = 200 }) {
  return (
    <Node at={at} size={[width, height]} tone={tone} kicker={kicker} title={title} align="left" top>
      <ul className="dk-list">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </Node>
  )
}

export function MedallionSlide() {
  return (
    <Slide
      section="The idea"
      title="Medallion layers: each adds trust, none loses data"
      legend={['bronze', 'silver', 'gold', 'alert']}
      caption="Bronze is never updated, so Silver and Gold can always be rebuilt from it."
    >
      <Canvas height={432}>
        <Wires>
          <Wire points={[[180, 131], [220, 131]]} />
          <Wire points={[[420, 131], [460, 131]]} />
          <Wire points={[[660, 131], [700, 131]]} />
          <Wire points={[[900, 131], [940, 131]]} />
          <Wire points={[[560, 262], [560, 332]]} dashed />
          <Wire points={[[320, 332], [320, 262]]} dashed />
          <Wire points={[[420, 382], [460, 382]]} dashed />
        </Wires>
        <Column at={[0, 0]} width={180} tone="outside" kicker="Sources" title="Free-text reports" items={['Physician emails (.eml)', 'Call-centre notes', 'PDF forms', 'Patient-portal messages']} />
        <Column at={[220, 0]} tone="bronze" kicker="Bronze" title="Raw, immutable" items={['Original bytes + parsed text', 'sha256 blocks duplicates', 'Never updated']} />
        <Column at={[460, 0]} tone="silver" kicker="Silver" title="Extracted, validated" items={['11 fields per report', 'Drug and event normalised', 'ICH E2D minimum checks']} />
        <Column at={[700, 0]} tone="gold" kicker="Gold" title="Case of record" items={['SCD Type 2 history', 'Current case via MERGE', 'Product dimension, KPI views']} />
        <Column at={[940, 0]} width={212} tone="outside" kicker="Consumers" title="Who reads Gold" items={['This UI and a SQL console', 'CDC feed: /api/changes', 'Databricks Delta tables']} />
        <Tag at={[560, 297]}>fails a rule</Tag>
        <Node at={[220, 332]} size={[200, 100]} tone="outside" kicker="Replay" sub="re-run Silver and Gold from Bronze, initial reports first" />
        <Node at={[460, 332]} size={[250, 100]} tone="alert" kicker="Quarantine" title="Rejected, not dropped" sub="reasons kept per document" />
      </Canvas>
    </Slide>
  )
}

export function ArchitectureSlide() {
  return (
    <Slide
      section="System overview"
      title="One FastAPI service, one PostgreSQL database, one UI"
      legend={['code', 'lake', 'store', 'outside']}
      caption="Small on purpose: every part can be explained, and each has a named production replacement."
    >
      <Canvas height={440}>
        <Zone at={[225, 0]} size={[610, 440]} label="Docker Compose · one EC2 host" />
        <Wires>
          <Wire points={[[180, 220], [250, 220]]} />
          <Wire points={[[390, 220], [425, 220]]} />
          <Wire points={[[617, 270], [617, 310]]} />
          <Wire points={[[810, 110], [895, 110]]} />
          <Wire points={[[790, 195], [852, 195], [852, 285], [895, 285]]} dashed />
        </Wires>
        <Node at={[0, 165]} size={[180, 110]} tone="outside" title="Browser" sub="React UI: ingest, cases, quarantine, dashboard, SQL" />
        <Node at={[250, 170]} size={[140, 100]} title="nginx" sub="serves the UI, proxies /api" />
        <Node at={[425, 36]} size={[385, 234]} top kicker="API · Python 3.12" title="FastAPI" sub="upload · samples · cases · CDC feed · SQL console" />
        <Node at={[445, 140]} size={[345, 110]} tone="code" kicker="Pipeline" title="parse → extract → validate → merge" sub="one transaction per report" />
        <Node at={[425, 310]} size={[385, 110]} tone="store" title="PostgreSQL 16" sub="schemas bronze · silver · gold · ops; a read-only analyst role for the SQL console" />
        <Node at={[895, 50]} size={[257, 120]} tone="lake" kicker="Databricks" title="Serverless SQL warehouse" sub="Gold changes MERGEd into Delta" />
        <Node at={[895, 230]} size={[257, 110]} tone="outside" kicker="AI" title="Claude (Anthropic API)" sub="Extraction behind a circuit breaker, plus the SQL and project assistant" />
      </Canvas>
    </Slide>
  )
}
