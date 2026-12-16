// Slides 5-9: the three layers in turn (with how the rules extractor reads text), then how quarantine and replay heal late data.
import { Canvas, Node, Tag, Wire, Wires } from '../diagram.jsx'
import { Slide } from '../Slide.jsx'

function Bullets({ items }) {
  return (
    <ul className="dk-list">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  )
}

function Fields({ rows }) {
  return (
    <dl className="dk-fields">
      {rows.map(([name, value]) => (
        <div key={name} style={{ display: 'contents' }}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

export function BronzeSlide() {
  return (
    <Slide
      section="Bronze"
      title="Bronze: every file lands once, byte for byte"
      legend={['code', 'bronze', 'outside']}
      caption="Bronze proves what arrived. Whether the facts changed is decided later, in Gold."
    >
      <Canvas height={400}>
        <Wires>
          <Wire points={[[170, 125], [220, 125]]} />
          <Wire points={[[420, 125], [470, 125]]} />
          <Wire points={[[670, 108], [700, 108], [700, 50], [730, 50]]} />
          <Wire points={[[670, 142], [700, 142], [700, 200], [730, 200]]} />
        </Wires>
        <Node at={[0, 75]} size={[170, 100]} tone="outside" title="A report" sub=".eml · .txt · .pdf · .json" />
        <Node at={[220, 75]} size={[200, 100]} tone="code" title="Hash the bytes" sub="sha256 is the file's identity" />
        <Node at={[470, 75]} size={[200, 100]} tone="code" title="Seen this hash?" sub="unique index on bronze.raw_documents" />
        <Node at={[730, 0]} size={[422, 100]} kicker="Yes · duplicate" title="Return the existing document" sub="nothing new in Bronze, Silver or Gold" />
        <Node at={[730, 150]} size={[422, 100]} tone="bronze" kicker="No · new" title="Store the raw bytes and the parsed text" sub="email headers and body, PDF text; never updated afterwards" />
        <Node at={[0, 290]} size={[368, 110]} title="Append-only" sub="Bronze rows are never updated or deleted" />
        <Node at={[392, 290]} size={[368, 110]} title="Replayable" sub="Silver and Gold can be rebuilt from Bronze at any time" />
        <Node at={[784, 290]} size={[368, 110]} title="Idempotent" sub="re-sending a file is a no-op, so retries are safe" />
      </Canvas>
    </Slide>
  )
}

export function SilverSlide() {
  return (
    <Slide
      section="Silver"
      title="Silver: extract eleven fields, then check the rules"
      legend={['silver', 'gold', 'alert']}
      caption="Claude extracts with structured output; the same dictionaries map its answer. If Claude fails, a circuit breaker hands over to the rules."
    >
      <Canvas height={430}>
        <Wires>
          <Wire points={[[400, 215], [440, 215]]} />
          <Wire points={[[770, 125], [810, 125]]} />
          <Wire points={[[890, 250], [890, 290]]} />
          <Wire points={[[1072, 250], [1072, 290]]} />
        </Wires>
        <Node at={[0, 0]} size={[400, 430]} align="left" top kicker="Raw text · sample 01">
          <div className="dk-raw" style={{ marginTop: 10 }}>
            Patient initials: <span className="dk-hl dk-hl-patient">R.K.</span>, a 67-year-old man with atrial fibrillation, was
            started on <span className="dk-hl dk-hl-drug">Cardiolix</span> (velaprazine){' '}
            <span className="dk-hl dk-hl-dose">5 mg twice daily</span> on 12 October 2026.
            <br />
            On 2 November 2026 he developed black tarry stools and weakness. He was admitted to hospital the same day with a{' '}
            <span className="dk-hl dk-hl-event">gastrointestinal bleed</span>; haemoglobin was 8.2 g/dL.{' '}
            <span className="dk-hl dk-hl-drug">Cardiolix</span> was withheld.
          </div>
        </Node>
        <Node at={[440, 0]} size={[330, 430]} tone="silver" align="left" top kicker="Silver record">
          <Fields
            rows={[
              ['Case', 'AE-2026-0142'],
              ['Report', 'Initial'],
              ['Drug', 'Cardiolix (velaprazine)'],
              ['Dose', '5 mg twice daily'],
              ['Event', 'Gastrointestinal haemorrhage'],
              ['Onset', '2 Nov 2026'],
              ['Serious', 'Yes · Hospitalization'],
              ['Outcome', 'Recovering'],
              ['Patient', 'R.K. · 67 · M'],
              ['Reporter', 'Physician · India'],
            ]}
          />
        </Node>
        <Node at={[810, 0]} size={[342, 250]} align="left" top kicker="Validation rules">
          <Bullets
            items={[
              'Initial report: patient, reporter, suspect drug and event all present (ICH E2D)',
              'Follow-up: names a case that already exists',
              'Dates: onset not in the future, not after the report was received',
            ]}
          />
        </Node>
        <Node at={[810, 290]} size={[160, 140]} tone="gold" kicker="Pass" title="Merge into Gold" />
        <Node at={[992, 290]} size={[160, 140]} tone="alert" kicker="Fail" title="Quarantine" sub="with every reason" />
      </Canvas>
    </Slide>
  )
}

const RULES = [
  ['Dictionary', 'drug and event lists', [['velaprazine', 'Cardiolix'], ['black tarry stools', 'GI haemorrhage']]],
  ['Pattern', 'regular expressions', [['67-year-old', 'age 67'], ['5 mg twice daily', 'dose']]],
  ['Keyword', 'serious, outcome', [['admitted to hospital', 'Hospitalization'], ['improving', 'Recovering']]],
  ['Negation', 'before a keyword', [['not hospitalised', 'not serious']]],
]

export function ExtractorSlide() {
  return (
    <Slide
      section="Silver · extraction"
      title="The rules extractor: dictionaries and patterns, no guessing"
      legend={['outside', 'silver', 'alert']}
      caption="Claude does this job first. If it is slow, down or switched off, these rules take over, so the pipeline never stops."
    >
      <Canvas height={430}>
        <Wires>
          <Wire points={[[300, 150], [340, 150]]} />
          <Wire points={[[792, 150], [832, 150]]} />
        </Wires>
        <Node at={[0, 0]} size={[300, 300]} tone="outside" align="left" top kicker="The reporter's words">
          <div className="dk-raw" style={{ marginTop: 8, fontSize: 13.5 }}>
            A <span className="dk-hl dk-hl-patient">67-year-old</span> man was started on{' '}
            <span className="dk-hl dk-hl-drug">Cardiolix</span> <span className="dk-hl dk-hl-dose">5 mg twice daily</span>.
            He developed <span className="dk-hl dk-hl-event">black tarry stools</span> and was{' '}
            <span className="dk-hl dk-hl-case">admitted to hospital</span>. He is{' '}
            <span className="dk-hl dk-hl-case">improving</span>.
          </div>
        </Node>
        <Node at={[340, 0]} size={[452, 300]} tone="silver" align="left" top kicker="Four kinds of rule">
          <div className="dk-rules">
            {RULES.map(([name, how, examples]) => (
              <div key={name} className="dk-rule">
                <div className="dk-rule-name">
                  {name}
                  <span>{how}</span>
                </div>
                <div className="dk-rule-examples">
                  {examples.map(([words, field]) => (
                    <div key={words}>
                      <span className="dk-mono">{words}</span> → <b>{field}</b>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </Node>
        <Node at={[832, 0]} size={[320, 300]} align="left" top kicker="Silver record">
          <Fields
            rows={[
              ['Drug', 'Cardiolix'],
              ['Event', 'GI haemorrhage'],
              ['Dose', '5 mg twice daily'],
              ['Age', '67'],
              ['Serious', 'Hospitalization'],
              ['Outcome', 'Recovering'],
              ['Confidence', 'fields found ÷ 11'],
            ]}
          />
        </Node>
        <Node at={[0, 330]} size={[368, 100]} title="Same text, same answer" sub="deterministic and free; about 5 ms per report" />
        <Node at={[392, 330]} size={[368, 100]} title="Every value traced" sub="the app highlights the words each field came from" />
        <Node at={[784, 330]} size={[368, 100]} tone="alert" title="Unknown words: quarantine" sub="a new drug name is flagged for review, never guessed" />
      </Canvas>
    </Slide>
  )
}

export function GoldSlide() {
  return (
    <Slide
      section="Gold · CDC"
      title="Gold: a follow-up adds a version, never overwrites"
      legend={['gold', 'code']}
      caption="A partial unique index guarantees exactly one current version per case."
    >
      <Canvas height={430}>
        <Wires>
          <Wire points={[[520, 125], [632, 125]]} />
        </Wires>
        <Tag at={[576, 104]}>follow-up</Tag>
        <Node at={[0, 0]} size={[520, 250]} align="left" top kicker="AE-2026-0142 · version 1 · initial email">
          <Fields
            rows={[
              ['outcome', 'Recovering'],
              ['seriousness', 'Hospitalization'],
              ['valid_from', 'when v1 was loaded'],
              ['valid_to', "v2's valid_from (closed)"],
              ['is_current', 'false'],
            ]}
          />
        </Node>
        <Node at={[632, 0]} size={[520, 250]} tone="gold" align="left" top kicker="AE-2026-0142 · version 2 · follow-up email">
          <Fields
            rows={[
              ['outcome', <span key="o" className="dk-new">Recovered</span>],
              ['seriousness', <span key="s">Hospitalization, <span className="dk-new">Life-threatening</span></span>],
              ['valid_from', 'when v2 was loaded'],
              ['valid_to', 'NULL (still valid)'],
              ['is_current', 'true'],
              ['changed_fields', 'outcome, seriousness_criteria'],
            ]}
          />
        </Node>
        <Node at={[0, 290]} size={[270, 140]} tone="code" kicker="No change?" title="row_hash" sub="same business facts → no new version" />
        <Node at={[294, 290]} size={[270, 140]} tone="code" kicker="Current state" title="SQL MERGE" sub="gold.ae_case keeps one row per case (SCD Type 1)" />
        <Node at={[588, 290]} size={[270, 140]} tone="code" kicker="Merge rules" title="Sticky, gap-filling" sub="seriousness never drops; later reports fill gaps, never blank them" />
        <Node at={[882, 290]} size={[270, 140]} tone="code" kicker="Downstream" title="CDC feed" sub="/api/changes?since=… returns every new version" />
      </Canvas>
    </Slide>
  )
}

const STEPS = [
  { kicker: '1 · fax arrives', title: 'Follow-up comes first', sub: 'case AE-2026-0199 is not in Gold yet, so it is quarantined with the reason', tone: 'alert' },
  { kicker: '2 · email arrives', title: 'Initial report lands', sub: 'creates AE-2026-0199 version 1', tone: 'code' },
  { kicker: '3 · one click', title: 'Replay from Bronze', sub: 'every document again: initial reports first, then by received date', tone: 'code' },
  { kicker: '4 · healed', title: 'Follow-up becomes v2', sub: 'Life-threatening added; quarantine cleared, audit trail kept', tone: 'gold' },
]

export function QuarantineSlide() {
  return (
    <Slide
      section="Quarantine & replay"
      title="Late data is quarantined, then healed by replay"
      legend={['alert', 'code', 'gold']}
      caption="Replay is safe because every step is idempotent: same Bronze in, same Gold out."
    >
      <Canvas height={390}>
        <Wires>
          {STEPS.slice(1).map((step, i) => (
            <Wire key={step.title} points={[[i * 300 + 252, 80], [i * 300 + 300, 80]]} />
          ))}
        </Wires>
        {STEPS.map((step, i) => (
          <Node key={step.title} at={[i * 300, 0]} size={[252, 160]} tone={step.tone} kicker={step.kicker} title={step.title} sub={step.sub} />
        ))}
        <Node at={[0, 220]} size={[560, 170]} align="left" kicker="Replay heals missing context">
          <Bullets items={['A follow-up that arrived before its initial report', 'A rule or a dictionary that was fixed in code and redeployed']} />
        </Node>
        <Node at={[592, 220]} size={[560, 170]} tone="alert" align="left" kicker="Replay cannot heal bad data">
          <Bullets items={['No identifiable patient, or an impossible date', 'Fix it at the source: the corrected re-send passes, and the bad one stays in quarantine for audit']} />
        </Node>
      </Canvas>
    </Slide>
  )
}
