-- =============================================================================
-- Medallion layers as PostgreSQL schemas
--   bronze : raw, immutable landing zone (what arrived, byte for byte)
--   silver : cleaned, typed, validated records (one row per document)
--   gold   : business-ready model (case current state + SCD2 history + dims)
--   ops    : pipeline audit trail
-- Every statement is idempotent so the API can run this file on every start.
-- =============================================================================
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;
CREATE SCHEMA IF NOT EXISTS ops;

-- ---------------------------------------------------------------- BRONZE ----
CREATE TABLE IF NOT EXISTS bronze.raw_documents (
    doc_id          BIGSERIAL   PRIMARY KEY,
    file_name       TEXT        NOT NULL,
    content_type    TEXT,
    source_channel  TEXT        NOT NULL,          -- email | call_center | pdf_form | patient_portal | ...
    sha256          CHAR(64)    NOT NULL UNIQUE,   -- idempotency key: identical bytes never land twice
    size_bytes      INTEGER     NOT NULL,
    raw_bytes       BYTEA       NOT NULL,          -- the original file, kept so we can always re-parse
    raw_text        TEXT        NOT NULL,          -- text extracted at landing time
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- SILVER ----
CREATE TABLE IF NOT EXISTS silver.ae_reports (
    doc_id                BIGINT      PRIMARY KEY REFERENCES bronze.raw_documents (doc_id),
    case_id               TEXT        NOT NULL,
    report_type           TEXT        NOT NULL CHECK (report_type IN ('initial', 'follow_up')),
    received_date         DATE,
    reporter_type         TEXT,
    reporter_country      TEXT,
    patient_initials      TEXT,
    patient_age           INTEGER     CHECK (patient_age BETWEEN 0 AND 120),
    patient_sex           CHAR(1)     CHECK (patient_sex IN ('M', 'F', 'U')),
    suspect_drug          TEXT,
    drug_generic          TEXT,
    dose_text             TEXT,
    event_verbatim        TEXT,                     -- the reporter's own words
    event_pt              TEXT,                     -- standardised (MedDRA-style) preferred term
    onset_date            DATE,
    is_serious            BOOLEAN,
    seriousness_criteria  TEXT[]      NOT NULL DEFAULT '{}',
    outcome               TEXT,
    extraction_method     TEXT        NOT NULL CHECK (extraction_method IN ('llm', 'rules')),
    extraction_confidence NUMERIC(3,2),
    processed_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_silver_ae_reports_case ON silver.ae_reports (case_id);

-- Records that failed validation are parked here with reasons, never silently dropped.
CREATE TABLE IF NOT EXISTS silver.quarantine (
    doc_id          BIGINT      PRIMARY KEY REFERENCES bronze.raw_documents (doc_id),
    reasons         TEXT[]      NOT NULL,
    extracted       JSONB,
    quarantined_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------ GOLD ----
CREATE TABLE IF NOT EXISTS gold.dim_product (
    product_key       SERIAL PRIMARY KEY,
    product_name      TEXT   NOT NULL UNIQUE,
    generic_name      TEXT,
    therapeutic_area  TEXT
);

-- SCD Type 2: every version of every case, with validity windows.
CREATE TABLE IF NOT EXISTS gold.ae_case_history (
    case_id               TEXT        NOT NULL,
    version               INTEGER     NOT NULL,
    product_key           INTEGER     REFERENCES gold.dim_product (product_key),
    suspect_drug          TEXT,
    drug_generic          TEXT,
    dose_text             TEXT,
    event_verbatim        TEXT,
    event_pt              TEXT,
    onset_date            DATE,
    is_serious            BOOLEAN,
    seriousness_criteria  TEXT[]      NOT NULL DEFAULT '{}',
    outcome               TEXT,
    patient_initials      TEXT,
    patient_age           INTEGER,
    patient_sex           CHAR(1),
    reporter_type         TEXT,
    reporter_country      TEXT,
    first_received        DATE,
    last_received         DATE,
    row_hash              CHAR(32)    NOT NULL,     -- md5 of business attributes: detects "no real change"
    changed_fields        TEXT[]      NOT NULL DEFAULT '{}',
    source_doc_id         BIGINT      REFERENCES bronze.raw_documents (doc_id),
    valid_from            TIMESTAMPTZ NOT NULL,
    valid_to              TIMESTAMPTZ,              -- NULL = still valid
    is_current            BOOLEAN     NOT NULL,
    PRIMARY KEY (case_id, version)
);
-- The database itself guarantees at most one current version per case.
CREATE UNIQUE INDEX IF NOT EXISTS ux_ae_case_history_one_current
    ON gold.ae_case_history (case_id) WHERE is_current;

-- SCD Type 1: latest state of each case — the table applications query.
CREATE TABLE IF NOT EXISTS gold.ae_case (
    case_id               TEXT        PRIMARY KEY,
    version               INTEGER     NOT NULL,
    product_key           INTEGER     REFERENCES gold.dim_product (product_key),
    suspect_drug          TEXT,
    drug_generic          TEXT,
    dose_text             TEXT,
    event_verbatim        TEXT,
    event_pt              TEXT,
    onset_date            DATE,
    is_serious            BOOLEAN,
    seriousness_criteria  TEXT[]      NOT NULL DEFAULT '{}',
    outcome               TEXT,
    patient_initials      TEXT,
    patient_age           INTEGER,
    patient_sex           CHAR(1),
    reporter_type         TEXT,
    reporter_country      TEXT,
    first_received        DATE,
    last_received         DATE,
    last_updated          TIMESTAMPTZ NOT NULL,
    source_doc_ids        BIGINT[]    NOT NULL DEFAULT '{}'
);

-- ------------------------------------------------------------------- OPS ----
CREATE TABLE IF NOT EXISTS ops.pipeline_events (
    event_id     BIGSERIAL   PRIMARY KEY,
    doc_id       BIGINT,
    stage        TEXT        NOT NULL,   -- bronze | silver | gold | replay
    status       TEXT        NOT NULL,   -- ok | duplicate | quarantined | no_change | error ...
    message      TEXT,
    duration_ms  INTEGER,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_pipeline_events_doc ON ops.pipeline_events (doc_id);

-- LLM answers keyed by content hash, model and prompt version: replays reuse them,
-- so the same Bronze text always gets the same Silver record and is never billed twice.
CREATE TABLE IF NOT EXISTS ops.llm_extractions (
    text_sha256     TEXT        NOT NULL,
    provider        TEXT        NOT NULL,   -- anthropic | bedrock
    model           TEXT        NOT NULL,
    prompt_version  TEXT        NOT NULL,
    fields          JSONB       NOT NULL,   -- the model's raw structured answer
    latency_ms      INTEGER,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (text_sha256, model, prompt_version)
);

-- Watermark for pushing Gold changes to downstream targets (e.g. Databricks Delta).
CREATE TABLE IF NOT EXISTS ops.sync_state (
    target          TEXT        PRIMARY KEY,
    watermark       TIMESTAMPTZ,            -- highest valid_from/valid_to already sent
    last_synced_at  TIMESTAMPTZ,
    last_rows       INTEGER,
    last_status     TEXT,
    last_message    TEXT
);

-- ----------------------------------------------------------- GOLD VIEWS ----
CREATE OR REPLACE VIEW gold.v_case_summary AS
SELECT c.*, p.therapeutic_area
FROM gold.ae_case c
LEFT JOIN gold.dim_product p USING (product_key);

CREATE OR REPLACE VIEW gold.v_cases_by_product AS
SELECT COALESCE(p.product_name, 'Unknown')       AS product,
       p.therapeutic_area,
       COUNT(*)                                   AS cases,
       COUNT(*) FILTER (WHERE c.is_serious)       AS serious
FROM gold.ae_case c
LEFT JOIN gold.dim_product p USING (product_key)
GROUP BY 1, 2;

CREATE OR REPLACE VIEW gold.v_cases_by_month AS
SELECT to_char(date_trunc('month', COALESCE(c.onset_date, c.first_received)), 'YYYY-MM') AS month,
       COUNT(*)                                   AS cases,
       COUNT(*) FILTER (WHERE c.is_serious)       AS serious
FROM gold.ae_case c
GROUP BY 1;

-- Regulatory clock: serious cases must reach regulators within 15 calendar days of first receipt.
-- Day 0 of the 15-day clock = the date the company first held the information that made the
-- case serious (ICH E2D), not the first receipt: a case that becomes serious on a follow-up
-- starts its clock on that follow-up. Taken from the SCD2 history.
-- (New columns go at the end so CREATE OR REPLACE VIEW works on existing databases.)
CREATE OR REPLACE VIEW gold.v_regulatory_clock AS
SELECT c.case_id,
       c.suspect_drug,
       c.event_pt,
       c.is_serious,
       c.first_received,
       CASE WHEN c.is_serious THEN s.serious_since + 15 END          AS expedited_due_date,
       CASE WHEN c.is_serious THEN 'Expedited (15-day)' ELSE 'Periodic report' END AS reporting_route,
       s.serious_since
FROM gold.ae_case c
LEFT JOIN LATERAL (
    SELECT min(h.last_received) AS serious_since
    FROM gold.ae_case_history h
    WHERE h.case_id = c.case_id AND h.is_serious
) s ON true;

-- AI assistant: one row per question. Enforces the usage limits and is the audit trail of
-- every answer (question, queries run, tokens, latency). Visitors are a salted IP hash.
CREATE TABLE IF NOT EXISTS ops.assistant_log (
    log_id        BIGSERIAL PRIMARY KEY,
    feature       TEXT        NOT NULL CHECK (feature IN ('sql', 'chat')),
    session_id    TEXT        NOT NULL,
    client_hash   TEXT        NOT NULL,
    question      TEXT        NOT NULL,
    queries       TEXT[]      NOT NULL DEFAULT '{}',
    answer        TEXT,
    ok            BOOLEAN     NOT NULL DEFAULT false,
    input_tokens  INT,
    output_tokens INT,
    latency_ms    INT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS assistant_log_session_idx ON ops.assistant_log (session_id, feature);
CREATE INDEX IF NOT EXISTS assistant_log_created_idx ON ops.assistant_log (created_at);
