# Adverse Event Intake Lakehouse: project facts

Reference for the in-app assistant. The README and the presentation's speaker notes follow
this file in the assistant's context.

## What it is
- A working MVP that turns messy adverse-event reports (emails, call-centre notes, faxes,
  patient-portal messages, PDF forms) into structured, versioned case records in PostgreSQL,
  using a medallion architecture (Bronze, Silver, Gold). The same design also runs on
  Databricks with Delta Lake.
- Built by Sugali Vijay as a portfolio demo for a data engineering role in the life-sciences
  domain. All data is synthetic and the drug names (Cardiolix, Oncovira, Hemavance, Neurexa,
  Immunora) are made up. There is no real patient data and no client name in the project.
- Live app: https://ae-lakehouse.vijay.one. Presentation: /#/deck (16 slides, press N for
  speaker notes). API reference (Swagger / OpenAPI): /api/docs. Demo video: /#/video (8 minutes,
  narrated, with chapters; the MP4 is served from S3 through CloudFront under /media/).
- Code: https://github.com/sugalivijaychari/adverse-event-lakehouse (work on `develop`,
  releases merged into `main`, features on `feature/*` branches).

## Technology
- Backend: Python 3.12, FastAPI, psycopg 3 with a connection pool, pypdf for PDF text.
  FastAPI was chosen over Django because this is an API-first service: typed request models,
  automatic OpenAPI docs and a small footprint. Django would fit an admin- or ORM-heavy app.
- Database: PostgreSQL 16 with four schemas: bronze, silver, gold and ops.
- Frontend: React (Vite), served by nginx, which also proxies /api to FastAPI.
- AI: Claude Opus 5.5 (`claude-opus-5-5`) through the Anthropic API, with structured output.
  Amazon Bedrock is supported as an alternative provider, but the AWS account's Bedrock
  quota for Anthropic models is zero, so the live app uses the Anthropic API.
- Packaging: Docker Compose with three containers (db, api, web).
- Hosting: one EC2 t3.medium in AWS Mumbai (ap-south-1) with an Elastic IP, served over
  HTTPS by CloudFront with an ACM certificate, at the custom domain ae-lakehouse.vijay.one.
- Databricks Free Edition (serverless) for the Delta Lake side.

## Medallion layers (PostgreSQL)
- Bronze `bronze.raw_documents`: every file as received, plus its extracted text, keyed by
  the SHA-256 of its bytes. Uploading the same bytes again is blocked as a duplicate.
- Silver `silver.ae_reports`: one structured, validated record per document.
  `silver.quarantine`: documents that failed validation, with every reason. Nothing is dropped.
- Gold `gold.ae_case_history`: SCD Type 2, one row per real change of a case, with
  valid_from, valid_to, is_current, row_hash and changed_fields.
  `gold.ae_case`: SCD Type 1 current state, maintained with a SQL MERGE.
  `gold.dim_product`: product master. Views: `gold.v_case_summary`,
  `gold.v_cases_by_product`, `gold.v_cases_by_month`, `gold.v_regulatory_clock`.
- Ops: `ops.pipeline_events` (audit trail: every stage, status, message and duration),
  `ops.sync_state` (Databricks sync watermark), `ops.llm_extractions` (cached Claude answers).

## Silver: extraction
- Rules extractor (backend/app/extraction/rules.py with reference_data.py), four kinds of rule:
  dictionaries (product names, 23 event patterns mapped to a preferred term, diagnosis
  before symptom), regular expressions (case id AE-YYYY-NNNN, dates, age, sex, initials,
  dose, country), keywords (seriousness and outcome), and negation (a keyword preceded by
  "no", "not", "denies", "without" within 45 characters is ignored). Confidence is the share
  of 11 key fields found. Deterministic, free and about 5 ms per report.
- Claude extractor (backend/app/extraction/claude_api.py): the model must answer in a fixed
  JSON schema (structured output), at low effort, with a server-side fallback model if a
  safety classifier declines. Its answer is then mapped through the same dictionaries, so
  an unknown drug stays unknown and goes to quarantine instead of being guessed.
- Order per document (backend/app/extraction/__init__.py): a cached Claude answer for the
  same text, model and prompt version; else a live Claude call if the circuit breaker is
  closed; else the rules. The breaker opens after 2 failures in a row and skips Claude for
  5 minutes. The cache makes replays reproducible and free.
- Measured on the 17 sample documents: Claude matched the rules on 15; on the other 2 it
  found more facts that the text supports. About 2 to 6 seconds and about $0.012 per document.
- Mode is set by the EXTRACTOR setting: rules, claude, bedrock or auto.

## Silver: validation (backend/app/validation.py)
- ICH E2D minimum criteria: an identifiable patient (initials, age or sex), a reporter, a
  suspect product found in the product master, and an adverse event.
- Date checks: no onset date in the future, no onset after the report was received.
- A follow-up must reference a case that already exists in Gold.

## Gold: change rules (backend/app/pipeline/gold.py)
- A follow-up creates a new version only if something really changed (row_hash compare).
- Seriousness criteria accumulate and seriousness is sticky: a case never silently becomes
  less serious.
- Identity attributes (product, event, patient initials) are set by the first report and
  later only gap-filled. A late-arriving report only fills gaps (like SEQUENCE BY).
- Regulatory clock: serious cases must be reported within 15 days. Day 0 is the date the
  case became serious, taken from the SCD2 history (ICH E2D).

## Reliability
- Idempotent ingest (SHA-256), and an identical re-sent report creates no new version.
- Silver and Gold are written in one transaction, so a case is never half-updated.
- Replay rebuilds Silver and Gold from Bronze, initial reports first and then by received
  date, so a follow-up that arrived before its initial report is healed.
- Quarantine instead of drop, an audit trail for every stage, the LLM circuit breaker and
  the LLM answer cache.

## CDC
- Inside the app, the SCD2 history is the change record, and GET /api/changes returns
  versions changed since a timestamp.
- Gold to Databricks (backend/app/databricks_sync.py), the "Sync changes to Databricks"
  button on the Dashboard: reads the watermark from ops.sync_state, selects every Gold
  version created or closed since then (with a 10-second overlap), sends them as one JSON
  parameter to a serverless SQL warehouse through the Databricks SQL Statement Execution
  API, MERGEs them into the Delta table on (case_id, version), and moves the watermark only
  after Databricks reports success. Running it twice inserts nothing (idempotent).
- This is query-based (watermark) CDC. In production, log-based CDC (Debezium on the
  PostgreSQL write-ahead log, or AWS DMS) would capture every change without polling.

## Databricks
- Target: catalog `workspace`, schema `ae_lakehouse` (set by DATABRICKS_SCHEMA).
  The app sync writes `app_gold_case_history` (Change Data Feed on) and the view
  `app_gold_case_current`.
- Notebook databricks/01_medallion_ae_pipeline.py: the same pipeline on Delta Lake. Auto
  Loader reads files from a Unity Catalog volume with trigger(availableNow=True) into
  bronze_raw_documents, then Silver, then Gold SCD2 with MERGE, plus Change Data Feed and
  time travel. Tested on Free Edition serverless.
- databricks/02_lakeflow_declarative_pipeline.sql: the same flow as a Lakeflow declarative
  pipeline. Also tested.
- No scheduler is configured. In production a Lakeflow Job would run it on a schedule or
  when a file arrives.

## SQL tab
- Read-only console: a separate `analyst` database login with SELECT only, read-only
  transactions, a 3-second statement timeout, one statement at a time, at most 200 rows.
- "Ask a question": Claude writes a PostgreSQL query from plain English (it can also query
  information_schema for questions about the database itself), the query runs on the
  read-only console, and Claude answers in a sentence. The query is always shown.

## API (FastAPI, see /api/docs)
- POST /api/documents (upload), GET /api/samples, POST /api/samples/{name}/ingest,
  GET /api/samples/{name}/preview, POST /api/pipeline/replay, POST /api/admin/reset (needs
  the admin token), GET /api/documents, GET /api/documents/{id}, GET /api/cases,
  GET /api/cases/{case_id}, GET /api/quarantine, GET /api/metrics, GET /api/changes,
  GET /api/sql/examples, POST /api/sql, POST /api/assistant/sql, POST /api/assistant/chat,
  GET /api/databricks/status, POST /api/databricks/sync, GET /api/health.

## Scheduling and deployment
- There are no cron jobs or Python schedulers. The pipeline is event-driven: each upload
  runs Bronze, Silver and Gold inside that API request. Replay and the Databricks sync run
  when a button is pressed.
- Deployment is pull-based (GitOps): on the server, a systemd timer checks GitHub every
  2 minutes and rebuilds the containers when the `develop` branch moves.
- Secrets (database passwords, admin token, Databricks token, Anthropic key) live only in a
  git-ignored .env on the server. In production they would be in AWS Secrets Manager.

## File map
- backend/app/main.py: FastAPI routes. config.py: settings from environment variables.
- backend/app/pipeline/run.py: ingest flow and replay. bronze.py, silver.py, gold.py: layers.
- backend/app/extraction/: rules.py, claude_api.py, llm.py (Bedrock and the circuit breaker),
  __init__.py (order, cache, mapping).
- backend/app/validation.py, reference_data.py, parsing.py (email, text and PDF to text).
- backend/app/schema.sql: all PostgreSQL schemas, tables and views.
- backend/app/sql_console.py: read-only console. backend/app/assistant/: SQL Ask and chat.
- backend/app/databricks_sync.py: Gold to Delta sync.
- databricks/: notebook and Lakeflow pipeline. infra/: EC2 deployment. scripts/: smoke test
  and sample generators. backend/tests/: unit tests. frontend/src/: React app and deck.

## Production next steps
- Land files in S3; log-based CDC with Debezium or DMS; Aurora PostgreSQL; Unity Catalog
  governance and PHI controls; Lakeflow Jobs for scheduling; MedDRA coding for event terms;
  Secrets Manager; single sign-on and role-based access; 21 CFR Part 11 audit controls.
