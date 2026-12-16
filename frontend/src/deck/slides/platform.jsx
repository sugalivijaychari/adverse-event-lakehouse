// Slides 9-12: reliability, the warehouse side of Gold, Databricks, and where it runs.
import { Fragment } from 'react'
import { Canvas, Node, Tag, Wire, Wires, Zone } from '../diagram.jsx'
import { Slide } from '../Slide.jsx'

const LAYER_COLOUR = {
  Bronze: ['#f8efe4', '#8a5a22'],
  Silver: ['#eef1f4', '#4b5563'],
  Gold: ['#fbf3d9', '#86680d'],
  Postgres: ['#e6f4f1', '#0f766e'],
  Sync: ['#f1ebfe', '#6d28d9'],
}
const FAILURES = [
  ['The same file is sent twice', 'sha256 unique index: returned as a duplicate, nothing re-processed', 'Bronze'],
  ['Same facts, different bytes', 'row_hash of the business fields matches: no new version', 'Gold'],
  ['A follow-up before its initial', 'quarantined with the reason; healed by replay from Bronze', 'Silver'],
  ['A crash halfway through', 'Silver, Gold and the audit event commit in one transaction', 'Postgres'],
  ['The LLM is slow or down', 'circuit breaker opens; the rules extractor takes over', 'Silver'],
  ['The Databricks sync fails', 'watermark moves only after success; a re-run is just a MERGE', 'Sync'],
  ['A report breaks a rule', 'quarantined with every reason, never silently dropped', 'Silver'],
]

export function ReliabilitySlide() {
  return (
    <Slide
      section="CDC & reliability"
      title="Every failure has a named answer"
      caption="Retries are safe because every write is idempotent: a hash for files, a hash for facts, a MERGE for rows."
    >
      <div className="dk-table" style={{ gridTemplateColumns: '330px 1fr 130px' }}>
        <div className="dk-th">What goes wrong</div>
        <div className="dk-th">What the pipeline does</div>
        <div className="dk-th">Where</div>
        {FAILURES.map(([problem, answer, layer]) => (
          <Fragment key={problem}>
            <div style={{ fontWeight: 600 }}>{problem}</div>
            <div style={{ color: '#334155' }}>{answer}</div>
            <div>
              <span className="dk-pill" style={{ background: LAYER_COLOUR[layer][0], color: LAYER_COLOUR[layer][1] }}>
                {layer}
              </span>
            </div>
          </Fragment>
        ))}
      </div>
    </Slide>
  )
}

const WINDOW_QUERY = `SELECT case_id, suspect_drug,
       first_received - onset_date AS lag_days,
       RANK() OVER (
         PARTITION BY suspect_drug
         ORDER BY first_received - onset_date DESC
       ) AS lag_rank
FROM gold.ae_case
WHERE onset_date IS NOT NULL;`

export function WarehouseSlide() {
  return (
    <Slide
      section="SQL & data warehousing"
      title="Gold is a small warehouse you can query safely"
      legend={['gold', 'store', 'code']}
      caption="The SQL tab runs queries like this live, so any number on the dashboard can be checked by hand."
    >
      <Canvas height={420}>
        <Wires>
          <Wire points={[[127, 150], [127, 190]]} />
          <Wire points={[[412, 150], [412, 190]]} head={false} />
        </Wires>
        <Node at={[0, 0]} size={[540, 150]} tone="gold" align="left" kicker="gold.ae_case_history · SCD Type 2" title="One row per version of a case" sub="valid_from, valid_to, is_current, row_hash, changed_fields, source document" />
        <Tag at={[127, 170]}>MERGE</Tag>
        <Node at={[0, 190]} size={[255, 110]} tone="gold" kicker="gold.ae_case" title="Current state" sub="one row per case (SCD Type 1)" />
        <Node at={[285, 190]} size={[255, 110]} tone="store" kicker="gold.dim_product" title="Product dimension" sub="brand → generic → therapeutic area" />
        <Node at={[0, 330]} size={[540, 90]} tone="store" align="left" kicker="Views" sub="v_regulatory_clock (15-day due dates) and the KPI views behind the dashboard" />
        <div style={{ position: 'absolute', left: 580, top: 0, width: 572 }}>
          <div style={{ fontSize: 13, fontWeight: 650, letterSpacing: '0.1em', textTransform: 'uppercase', color: '#64748b', marginBottom: 8 }}>
            Report lag per product · a window function
          </div>
          <pre className="dk-code">{WINDOW_QUERY}</pre>
        </div>
        <Node at={[580, 300]} size={[572, 120]} tone="code" align="left" kicker="SQL console" title="Read-only by construction" sub="analyst role with SELECT only, a read-only transaction, and a 3-second statement timeout" />
      </Canvas>
    </Slide>
  )
}

export function DatabricksSlide() {
  return (
    <Slide
      section="Databricks"
      title="Databricks: the app syncs to Delta, and runs natively"
      legend={['code', 'lake']}
      caption="Same five cases and the same versions in all three places: the app, the notebook and the Lakeflow pipeline."
    >
      <Canvas height={430}>
        <Zone at={[0, 0]} size={[540, 430]} label="From the app · Sync button" />
        <Zone at={[612, 0]} size={[540, 430]} tone="lake" label="Native in Databricks · notebook" />
        <Wires>
          <Wire points={[[270, 134], [270, 164]]} />
          <Wire points={[[270, 254], [270, 284]]} />
          <Wire points={[[882, 120], [882, 140]]} />
          <Wire points={[[882, 216], [882, 236]]} />
          <Wire points={[[882, 312], [882, 340]]} dashed head={false} />
        </Wires>
        <Node at={[24, 44]} size={[492, 90]} tone="code" title="Gold versions since the watermark" sub="kept in ops.sync_state, with a 10-second overlap so nothing is missed" />
        <Node at={[24, 164]} size={[492, 90]} tone="lake" title="SQL Statement Execution API" sub="serverless warehouse; the rows travel as one JSON parameter" />
        <Node at={[24, 284]} size={[492, 120]} tone="lake" title="MERGE INTO app_gold_case_history" sub="a Delta table with Change Data Feed on; press Sync twice and the second run inserts 0, updates 0" />
        <Node at={[636, 44]} size={[492, 76]} tone="lake" title="Auto Loader → Bronze" sub="incremental file ingest with checkpoints" />
        <Node at={[636, 140]} size={[492, 76]} tone="lake" title="Silver and quarantine" sub="the same validation rules as DataFrame filters" />
        <Node at={[636, 236]} size={[492, 76]} tone="lake" title="Gold SCD Type 2" sub="window functions + MERGE; Change Data Feed and time travel" />
        <Tag at={[882, 326]} plain>
          or, declared instead of coded
        </Tag>
        <Node at={[636, 340]} size={[492, 70]} tone="code" title="Lakeflow Declarative Pipeline" sub="expectations + APPLY CHANGES … STORED AS SCD TYPE 2" />
      </Canvas>
    </Slide>
  )
}

export function AwsSlide() {
  return (
    <Slide
      section="Deployment"
      title="AWS Mumbai: CloudFront in front, deployed by git"
      legend={['code', 'store', 'outside']}
      caption="Production would move Postgres to RDS, files to S3 and the API to ECS, all defined in Terraform."
    >
      <Canvas height={420}>
        <Zone at={[650, 0]} size={[502, 330]} label="EC2 t3.medium · ap-south-1" />
        <Wires>
          <Wire points={[[130, 165], [170, 165]]} />
          <Wire points={[[360, 165], [400, 165]]} />
          <Wire points={[[610, 165], [636, 165], [636, 79], [674, 79]]} />
          <Wire points={[[779, 114], [779, 134]]} />
          <Wire points={[[779, 204], [779, 224]]} />
        </Wires>
        <Node at={[0, 120]} size={[130, 90]} tone="outside" title="Visitor" />
        <Node at={[170, 110]} size={[190, 110]} kicker="DNS" title="Own domain" sub="ae-lakehouse.vijay.one, a CNAME" />
        <Node at={[400, 100]} size={[210, 130]} kicker="CDN" title="CloudFront" sub="HTTPS with an ACM certificate; API never cached" />
        <Node at={[674, 44]} size={[210, 70]} tone="store" kicker="container" title="nginx" />
        <Node at={[674, 134]} size={[210, 70]} tone="code" kicker="container" title="FastAPI" />
        <Node at={[674, 224]} size={[210, 80]} tone="store" kicker="container" title="PostgreSQL" sub="data on a Docker volume" />
        <Node at={[908, 44]} size={[220, 260]} tone="code" align="left" top kicker="Deploys" title="Pull-based GitOps">
          <ul className="dk-list">
            <li>systemd timer: git fetch every 2 minutes</li>
            <li>develop moved → docker compose up --build</li>
            <li>no SSH port open</li>
          </ul>
        </Node>
        <Node at={[0, 360]} size={[1152, 60]} align="left" sub="Elastic IP · security group allows port 80 only · IMDSv2 · secrets generated on the instance at first boot · about $1.25 a day" />
      </Canvas>
    </Slide>
  )
}
