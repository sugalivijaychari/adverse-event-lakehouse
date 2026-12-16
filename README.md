# Adverse Event Intake Lakehouse

Turning **unstructured pharmacovigilance reports** (emails, call-centre logs, PDF forms,
patient-portal messages, faxes) into **structured, validated, versioned case records in a
relational database**, using a **Medallion (Bronze → Silver → Gold)** pipeline with
**CDC** semantics, plus the same pipeline at lakehouse scale on **Databricks / Delta Lake**.

> All data in this repository is synthetic and every product name is fictional.

**Stack:** Python · FastAPI · PostgreSQL 16 · React (Vite) · Docker Compose · AWS EC2 (ap-south-1) ·
Amazon Bedrock (optional LLM extraction) · Databricks (SQL Statement API, Delta Lake, Auto Loader, MERGE, Change Data Feed, Lakeflow)

---

## The problem

A drug-safety team receives adverse-event reports in every shape: a doctor's email, a nurse's
phone call typed up by a call centre, a scanned CIOMS form, a patient's portal message. Each one
must become a structured case (patient, reporter, suspect product, event, seriousness, outcome)
because regulators require serious cases to be reported within **15 calendar days**.
Follow-up reports arrive later and change existing cases. Nothing can be lost, everything must be
auditable, and the same report must never create two cases.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        E[Email .eml]
        C[Call-centre log]
        P[PDF form]
        W[Portal / fax]
    end
    subgraph Bronze["BRONZE · raw, immutable"]
        B[(bronze.raw_documents<br/>original bytes + text<br/>sha256 UNIQUE)]
    end
    subgraph Silver["SILVER · validated"]
        X{{Extract<br/>LLM → rules fallback}}
        V{{Validate<br/>ICH E2D minimum criteria}}
        S[(silver.ae_reports)]
        Q[(silver.quarantine<br/>+ reasons)]
    end
    subgraph Gold["GOLD · business-ready"]
        H[(gold.ae_case_history<br/>SCD Type 2)]
        G[(gold.ae_case<br/>SCD Type 1 via MERGE)]
        D[(gold.dim_product)]
        K[[KPI views · regulatory clock]]
    end
    E & C & P & W -->|FastAPI upload| B --> X --> V
    V -->|valid| S --> H --> G
    V -->|invalid| Q
    G --- D
    G --> K
    G -->|/api/changes CDC feed| DBX[Databricks / Delta Lake]
    G --> UI[React UI + read-only SQL]
```

| Layer | Tables | What it guarantees |
|---|---|---|
| **Bronze** | `bronze.raw_documents` | Every document is kept byte-for-byte, exactly once (`sha256 UNIQUE` + `INSERT … ON CONFLICT DO NOTHING`). Append-only, so Silver/Gold can always be rebuilt. |
| **Silver** | `silver.ae_reports`, `silver.quarantine` | One typed, standardised record per document (product dictionary, MedDRA-style event terms, day-first dates). Records that fail validation are **quarantined with reasons, never dropped**. |
| **Gold** | `gold.ae_case_history`, `gold.ae_case`, `gold.dim_product`, views | One row per case version (SCD2: `valid_from`/`valid_to`/`is_current`, a partial unique index guarantees one current row), the latest state per case (maintained with SQL `MERGE`), KPIs and the 15-day regulatory clock. |
| **Ops** | `ops.pipeline_events` | Audit trail of every stage for every document (status, message, duration). |

## Reliability features

| Problem | How it is handled |
|---|---|
| Same file uploaded twice | Content hash in Bronze → "duplicate blocked", nothing downstream runs. |
| Same facts, different bytes (re-sent email) | Gold compares an MD5 hash of the business attributes → "no change", no new version. |
| Crash halfway through | Bronze commits alone (never lose input). Silver + Gold + audit events commit in **one transaction** — never half-loaded. |
| Bad / incomplete document | Validation rules → `silver.quarantine` with readable reasons. |
| Follow-up arrives before its initial report | Quarantined as late-arriving data; **Replay from Bronze** applies initial reports first, then by received date, and heals it. |
| Older report processed after a newer one | Sequenced by received date: a late report only fills gaps, never overwrites newer facts. |
| LLM outage / throttling | Circuit breaker: after 2 failures Bedrock is skipped for 5 minutes and the rule-based extractor is used. |
| Reprocessing after a logic change | `POST /api/pipeline/replay` rebuilds Silver and Gold deterministically (case ids are derived, not random). |
| Concurrent updates to one case | `SELECT … FOR UPDATE` on the current version row. |
| Ad-hoc SQL on a public demo | Separate non-superuser `analyst` role, read-only transactions, 3 s timeout, single statement, row cap. |

## CDC (change data capture)

* **Within the pipeline:** a follow-up report is a change event for an existing case. Gold applies
  it as SCD Type 2: the current version is closed (`valid_to = now`) and a new version is inserted
  with `changed_fields`. Rules: seriousness criteria accumulate (a case never silently becomes less
  serious), identity fields (product, event, patient initials) are only gap-filled, late reports only fill gaps.
* **Out of the pipeline:** `GET /api/changes?since=<watermark>` is a query-based CDC feed of every
  Gold version — what a downstream consumer (e.g. a Databricks job) would poll.
* **App → Databricks:** the **Sync changes to Databricks** button (Dashboard tab, `POST /api/databricks/sync`)
  sends every Gold version created or closed since the last watermark (`ops.sync_state`) to a serverless SQL
  warehouse through the **SQL Statement Execution API**: the rows travel as one JSON *parameter* (no SQL
  string-building) and are `MERGE`d into the Delta table `workspace.ae_lakehouse.app_gold_case_history`
  (Change Data Feed on) keyed by `(case_id, version)`. A small overlap window re-sends borderline rows and
  MERGE makes that harmless: pressing the button twice inserts nothing. *Full refresh* adds
  `WHEN NOT MATCHED BY SOURCE THEN DELETE` to mirror the app exactly.
* **On Databricks:** the notebook uses Delta `MERGE` + **Change Data Feed** (`table_changes`), and
  the Lakeflow version uses `APPLY CHANGES … STORED AS SCD TYPE 2` (`AUTO CDC` in newer releases).
* **Production upgrade:** log-based CDC from the database WAL with Debezium or AWS DMS instead of polling.

## Run it locally

Requires Docker.

```bash
docker compose up -d --build          # UI on http://localhost:8080, API docs on http://localhost:8080/api/docs
```

Then open the **Ingest** tab and click the sample documents in order (01 → 10), or run the scripted demo:

```bash
ADMIN_TOKEN=local-test docker compose up -d --build
python scripts/smoke_test.py http://localhost:8000 --reset-token local-test   # 25 end-to-end checks
```

A 15-slide walkthrough of the design is built into the app: click **▶ Presentation** in the header, or open `/#/deck`. Arrow keys move between slides, **N** shows the speaker notes and **F** goes full screen.

Each sample has a **View** button that shows the original file (the email, the call note, the PDF itself) and the text the pipeline will read, before you ingest it.

For a live demo with documents the app has never seen, generate a fresh set and drag them onto the upload area (11 → 17). The folder is git-ignored; its README says what each file shows:

```bash
pip install fpdf2 && python scripts/make_demo_inbox.py   # writes demo-inbox/
```

Unit tests for extraction (no database needed):

```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest -q
```

### LLM extraction (optional)

Set `EXTRACTOR=auto` to extract with **Amazon Bedrock** (Claude, forced tool use → typed JSON) and fall
back to rules on any failure. The default model is the India-only inference profile
`in.anthropic.claude-haiku-4-5-20251001-v1:0` (data stays in Indian AWS regions). The rule-based extractor
is the default because it is deterministic, free and explainable.

## Deploy (AWS, Mumbai)

`infra/deploy_ec2.py` creates a security group (HTTP 80 only) and one Ubuntu 24.04 EC2 instance whose
user-data installs Docker and runs the compose stack. A systemd timer redeploys automatically when
the `develop` branch moves (pull-based, GitOps style), so the instance has **no SSH key and no admin
port**. Secrets are generated on the instance at first boot and never stored in git.

Viewers reach it over HTTPS at **https://ae-lakehouse.vijay.one**: a CloudFront distribution with an ACM
certificate (us-east-1, DNS-validated) terminates TLS, redirects HTTP to HTTPS, disables caching (every
request is dynamic) and forwards to the instance over HTTP. The domain's DNS has two CNAME records: one
that proves the name for the certificate, and one that points the name at the distribution.

## Databricks

See [`databricks/`](databricks/README.md): the same medallion pipeline on Delta Lake
(Auto Loader incremental ingestion, quarantine, SCD2 with window functions, `MERGE`, Change Data
Feed, time travel) and a Lakeflow Declarative Pipelines version with expectations and `APPLY CHANGES`.

Querying what the app pushed (Databricks SQL editor):

```sql
SELECT case_id, version, outcome, is_serious, valid_from, valid_to, is_current
FROM workspace.ae_lakehouse.app_gold_case_history ORDER BY case_id, version;

DESCRIBE HISTORY workspace.ae_lakehouse.app_gold_case_history;          -- one MERGE per sync
SELECT * FROM table_changes('workspace.ae_lakehouse.app_gold_case_history', 1);  -- Change Data Feed
```

To enable the sync, set `DATABRICKS_HOST`, `DATABRICKS_TOKEN` and `DATABRICKS_WAREHOUSE_ID` in `.env`
(see `.env.example`).

## Design decisions

* **FastAPI over Django for the ingestion API** — async-friendly, Pydantic validation, automatic
  OpenAPI docs at `/api/docs`. Django (with its admin) would be the natural choice for a case-review
  back office for safety reviewers on top of the same Gold tables.
* **Plain SQL, no ORM** — the pipeline is SQL-heavy (`MERGE`, partial unique indexes, `FOR UPDATE`,
  window functions); writing it directly keeps it visible and tunable.
* **Medallion layers as PostgreSQL schemas** — the same contract as a lakehouse, at MVP scale. The
  Databricks notebook shows how the same layers look on Delta Lake when volume grows.
* **Rules first, LLM optional** — regulated data needs explainable, reproducible results; the LLM
  adds recall on messy text, the rules guarantee the pipeline never stops.

## What production would add

S3 landing + Auto Loader, Lakeflow Declarative Pipelines with expectations, Unity Catalog lineage and
column masks for patient data, log-based CDC (Debezium / DMS), RDS/Aurora with Multi-AZ, ECS Fargate
behind an ALB with HTTPS, Terraform/CDK, Secrets Manager, CloudWatch alarms, the licensed MedDRA
dictionary, E2B(R3) export to regulators, and human review of low-confidence extractions.
