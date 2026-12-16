// What the presenter says on each slide (press N to show them under the slide).
// Written to be said out loud, for an audience of data engineers.
export const NOTES = {
  title: [
    'This is a small, working version of the use case in the role: unstructured medical text in, structured records in a relational database out.',
    'The picture is the whole idea. A free-text email on the left becomes a structured, versioned case on the right, and the raw email is never lost.',
    'It is built on the stack in the job description: Python and FastAPI, PostgreSQL, React, Databricks with Delta Lake, and AWS. All the data is synthetic and the drug names are made up.',
  ],
  problem: [
    'In pharma, a report of a side effect is called an adverse event, and companies are legally required to collect and report them. Reports arrive as emails, call-centre notes, PDF forms and portal messages: free text.',
    'Three rules make this harder than ordinary ETL. You cannot lose a report. A report only becomes a valid case when it has four facts: an identifiable patient, a reporter, a suspect drug and an event; that is the ICH E2D minimum. And serious cases must be reported to the regulator within 15 calendar days.',
    'So the pipeline must keep the raw input forever, reject incomplete reports with a reason instead of dropping them, and keep every version of a case so we can show what was known and when.',
  ],
  medallion: [
    'The answer is the medallion architecture. Bronze keeps the raw file exactly as it arrived. Silver extracts and validates the fields. Gold holds the case of record that people and systems read.',
    'Anything that fails validation goes to quarantine with its reasons. It is rejected, not dropped, and it can come back later.',
    'Because Bronze is never updated, I can always rebuild Silver and Gold from it. That is what the replay button does, and it is the basis of most of the reliability story.',
  ],
  architecture: [
    'Physically it is small on purpose: a React UI, nginx, one FastAPI service, and PostgreSQL, all in Docker Compose on one EC2 host.',
    'The pipeline is plain Python inside the API: parse, extract, validate, merge. Each report is processed in one database transaction. The medallion layers are PostgreSQL schemas: bronze, silver, gold, plus ops for the audit trail and sync state.',
    'Two things sit outside. Databricks receives Gold changes through its SQL Statement API. Claude, through the Anthropic API, extracts the fields with structured output, behind a circuit breaker with the rules as fallback. Claude also powers the plain-English SQL box and the Ask AI assistant, both read-only and limited to 20 questions per session.',
  ],
  bronze: [
    'Bronze is about never losing anything and never processing anything twice.',
    'When a file arrives I take the sha256 of its bytes. If that hash is already in bronze.raw_documents, which has a unique index on it, the API returns the existing document and nothing else happens. That makes ingestion idempotent: a client can safely retry.',
    'Otherwise I store the raw bytes and the parsed text: for an email, the headers and the decoded body; for a PDF, the extracted text. Bronze rows are append-only, so they are the source of truth for any replay.',
  ],
  extractor: [
    'How does a rule-based extractor read free text? With four kinds of rule. Dictionaries: a product list maps a brand or generic name to the product and its therapeutic area, and an event list maps the reporter\'s own words to one standard term, so "GI bleeding", "black tarry stools" and "melaena" all become gastrointestinal haemorrhage. A diagnosis wins over a symptom.',
    'Patterns are regular expressions for fields with a shape: the case ID AE-2026-0142, dates, "67-year-old", "5 mg twice daily", initials, country, including city to country. Keywords decide seriousness and outcome: "admitted to hospital" is Hospitalization, "improving" is Recovering. And a negation check looks just before each keyword, so "not hospitalised" does not make a case serious.',
    'Confidence is the share of the eleven key fields found. The trade-off: rules are deterministic, free and explainable, but they only know the words in their lists. An unknown drug name sends the report to quarantine instead of producing wrong data. That is the gap Claude fills: it understands phrasing it has never seen. In the live app Claude extracts first; its answer is mapped through these same dictionaries, every answer is cached by a hash of the text so a replay is reproducible, and if Claude fails the rules take over. On the 17 test documents Claude matched the rules on 15 and found more facts on the other 2.',
  ],
  silver: [
    'Silver turns text into fields. The default extractor is rules: regular expressions plus reference dictionaries for drug names and event terms. It also handles negation, so "not hospitalised" does not count as hospitalisation.',
    'It extracts eleven fields, and normalises them: the brand name maps to a generic name, and the verbatim words map to a standard event term, here "gastrointestinal haemorrhage".',
    'Then validation. Initial reports must meet the ICH E2D minimum; follow-ups must name a case that already exists; dates must make sense. Pass goes to Gold; fail goes to quarantine with every reason, not just the first.',
  ],
  gold: [
    'Gold is where change data capture happens. A follow-up report for an existing case does not overwrite it. The current version is closed by setting valid_to, and a new version is inserted with valid_to null. That is SCD Type 2.',
    'Here the follow-up email changed the outcome to recovered and added life-threatening. Version 1 is still there, so I can answer: what did we know about this case on any date?',
    'If a report carries the same facts in different bytes, a hash of the business fields matches and no fake version is created. A SQL MERGE keeps a current-state table with one row per case, and a CDC feed gives downstream systems every new version since a timestamp.',
  ],
  quarantine: [
    'Here is the late-arriving data problem. A follow-up fax arrives before its initial report. Its case does not exist yet, so it is quarantined with that reason.',
    'When the initial report arrives, I click replay. Replay reprocesses every document from Bronze in business order: initial reports first, then by received date. Now the follow-up finds its case and merges in as version 2, and its audit trail shows both events.',
    'Replay fixes missing context or a bug fixed in code. It cannot fix bad data, like a report with no patient; that has to be fixed at the source, and the corrected re-send passes while the bad one stays for audit.',
  ],
  reliability: [
    'This slide is the reliability checklist. For every failure I can think of, there is a specific mechanism, and you can see most of them in the demo.',
    'The common idea is idempotency. A hash for files, a hash for facts, and a MERGE for rows mean any step can be retried or replayed without creating duplicates.',
    'And atomicity: Silver, Gold and the audit event for a report are committed in one transaction, so a crash never leaves a case half-written.',
  ],
  warehouse: [
    'Gold is modelled like a small warehouse. The history table is the SCD Type 2 fact table. The current case table is SCD Type 1, maintained with MERGE. There is a product dimension, and views such as the regulatory clock.',
    'The query on the right is one of the console examples: a window function that ranks cases by reporting lag within each product. RANK OVER PARTITION BY is a typical warehouse question.',
    'The SQL console is safe by construction: it connects as a separate analyst role that only has SELECT, in a read-only transaction, with a three-second timeout.',
  ],
  databricks: [
    'There are two Databricks stories. On the left, the app pushes Gold changes to Databricks: everything since a watermark, through the SQL Statement Execution API, MERGEd into a Delta table keyed on case and version. Press it twice and the second run changes nothing.',
    'On the right, the same pipeline written natively for Databricks: Auto Loader for incremental ingestion with checkpoints, the same validation as DataFrame filters, SCD Type 2 with window functions and MERGE, plus Change Data Feed and time travel.',
    'And the production way: a Lakeflow Declarative Pipeline, where I only declare the tables, expectations handle quarantine, and APPLY CHANGES STORED AS SCD TYPE 2 replaces my hand-written MERGE. All three produce the same five cases.',
  ],
  aws: [
    'It runs in the Mumbai region. My own domain points to CloudFront, which terminates HTTPS with an ACM certificate and forwards to one EC2 instance running the three containers.',
    'Deployment is pull-based GitOps: a systemd timer on the instance fetches the develop branch every two minutes and rebuilds when it moves. So there is no SSH port open; the security group only allows port 80.',
    'It costs about a dollar and a quarter a day. For production I would use RDS for PostgreSQL, S3 for the files, ECS for the API, and Terraform for all of it.',
  ],
  role: [
    'To connect this back to the role: every line of the job description has a concrete place in this project.',
    'Django is the one item I did not use. I chose FastAPI for a lightweight, typed ingestion API; for a case-review portal with an admin and permissions, Django would be my choice.',
  ],
  production: [
    'This is what I would add for production. Files would land in S3 and be ingested with Auto Loader. Source systems would use log-based CDC, with Debezium or DMS. Unity Catalog would give lineage and mask patient data.',
    'On the domain side: MedDRA coding of event terms, E2B(R3) submission to regulators, and GxP validation with 21 CFR Part 11 audit trails and electronic signatures.',
    'And the honest limits. The rules extractor is tuned to the synthetic samples. I treat every serious case as a 15-day case, while the real rule is serious and unexpected. There is no sign-in, and no database backups yet.',
  ],
  closing: [
    'The fastest way to understand it is to use it: view a raw report and ingest it, upload a follow-up and watch version 2 appear, send a report that breaks a rule, then sync Gold to Databricks.',
    'Thank you. I am happy to go deeper into any layer, or to show the code behind any slide.',
  ],
}
