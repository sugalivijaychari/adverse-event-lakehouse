-- =====================================================================================================
-- 02_lakeflow_declarative_pipeline.sql
-- REFERENCE IMPLEMENTATION - Lakeflow Declarative Pipelines (formerly Delta Live Tables), SQL
-- =====================================================================================================
-- The declarative, production version of notebook 01_medallion_ae_pipeline.py. Notebook 01 spells every
-- step out by hand (Auto Loader + checkpoint, DQ arrays, window-function SCD2, MERGE). Here you only
-- declare the tables; the pipeline engine handles checkpoints, incremental processing, retries,
-- dependency order, lineage and data-quality metrics.
--
--   notebook 01                                   this pipeline
--   -------------------------------------------   --------------------------------------------------
--   readStream.format("cloudFiles") + checkpoint  STREAMING TABLE ... FROM STREAM read_files(...)
--   dq_reasons array + quarantine table           CONSTRAINT ... EXPECT ... ON VIOLATION DROP ROW
--                                                 + a quarantine streaming table with the reasons
--   first()/last()/lead() window functions        APPLY CHANGES ... SEQUENCE BY ... STORED AS SCD TYPE 2
--   row_hash "no real change" detection           TRACK HISTORY ON * EXCEPT (lineage columns)
--   MERGE into gold_ae_case                       materialized view over the SCD2 table (__END_AT IS NULL)
--
-- How to run it on Databricks Free Edition (serverless):
--   1. Run notebook 01 once: it creates the schema, the `landing` volume and lands the sample files.
--   2. Jobs & Pipelines -> Create -> ETL pipeline. Default catalog `workspace`; pick a target schema that
--      is NOT the notebook's (e.g. `ae_lakehouse_ldp`) so the two demos never overwrite each other.
--   3. Add this file as the pipeline source code (add existing file / paste into a new SQL file).
--      If your volume path differs, edit the path in bronze_raw_documents below.
--   4. Serverless is the only option on Free Edition. Click Run pipeline, then look at the graph
--      (lineage), the expectation metrics on silver_ae_reports, and the SCD2 table.
--
-- Status: tested on Databricks Free Edition (serverless, CURRENT channel) on 2026-12-16 with all 11
-- landed files: Bronze 11, Silver 10, quarantine 1 (sample 08), Gold 5 cases - the same Gold state as
-- notebook 01 and the PostgreSQL app, including the out-of-order follow-up for AE-2026-0199.
-- All data is synthetic; product names are fictional.
-- =====================================================================================================


-- -----------------------------------------------------------------------------------------------------
-- BRONZE: incremental, exactly-once ingestion of raw files (Auto Loader under the hood)
-- -----------------------------------------------------------------------------------------------------
CREATE OR REFRESH STREAMING TABLE bronze_raw_documents
COMMENT 'Raw adverse-event documents, one row per landed file. Append-only audit record.'
TBLPROPERTIES ('quality' = 'bronze')
AS SELECT
  value                            AS raw_text,
  _metadata.file_path              AS file_path,
  _metadata.file_name              AS file_name,
  _metadata.file_modification_time AS file_modification_time,
  sha2(value, 256)                 AS sha256,
  current_timestamp()              AS ingested_at
FROM STREAM read_files(
  '/Volumes/workspace/ae_lakehouse/landing/ae_documents',
  format    => 'text',
  wholeText => true
);


-- -----------------------------------------------------------------------------------------------------
-- SILVER (1/3): extraction. Same rules as notebook 01, written so they stay stateless per row:
-- window functions (row_number) are not allowed on a stream, so the best dictionary match is picked
-- with higher-order functions instead: transform() the dictionary into (rank, position, value) structs
-- and take array_min() - struct ordering gives "best tier, then earliest mention".
-- Dictionaries are inline for brevity; in production they come from governed UC tables.
-- -----------------------------------------------------------------------------------------------------
CREATE OR REFRESH STREAMING TABLE silver_extracted
COMMENT 'One row per document with the fields extracted by regex + dictionaries (before data-quality rules).'
TBLPROPERTIES ('quality' = 'silver')
AS
WITH docs AS (
  SELECT
    b.sha256, b.file_name, b.file_path, b.ingested_at, b.raw_text,
    regexp_replace(b.raw_text,
      r'(?i)\b(?:no|not|never|denies|denied|without|negative for|did not|didn.t|wasn.t|was not)\b[^.;\n]{0,25}',
      ' [negated] ') AS text_affirmed,
    r'(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{4})' AS date_rx,
    r'\d+(?:\.\d+)?\s?(?:mg|mcg|g|ml|units?|iu)\b(?:/(?:kg|m2))?(?:\s+(?:orally|subcutaneously|intravenously|iv|sc|po)\b)?(?:\s+(?:once|twice|three times)?\s*(?:a day|daily|weekly|every \d+ (?:days|weeks)|bid|tid|od|qd)\b)?' AS dose_rx
  FROM STREAM(bronze_raw_documents) b
),
matched AS (
  SELECT d.*,
    -- product master: earliest mention of a brand or generic name
    array_min(filter(transform(
      array(
        named_struct('product', 'Cardiolix', 'generic', 'velaprazine', 'area', 'Cardiovascular'),
        named_struct('product', 'Oncovira',  'generic', 'trastelimab', 'area', 'Oncology'),
        named_struct('product', 'Hemavance', 'generic', 'rexolutide',  'area', 'Hematology'),
        named_struct('product', 'Immunora',  'generic', 'selumacept',  'area', 'Immunology'),
        named_struct('product', 'Neurexa',   'generic', 'dexanoprine', 'area', 'Neuroscience')
      ),
      p -> named_struct(
             'pos', regexp_instr(d.raw_text, concat(r'(?i)\b(?:', p.product, '|', p.generic, r')\b')),
             'product', p.product, 'generic', p.generic, 'area', p.area)),
      m -> m.pos > 0)) AS product_match,
    -- event dictionary (MedDRA stand-in): best tier (1 = diagnosis, 2 = symptom), then earliest mention
    array_min(filter(transform(
      array(
        named_struct('tier', 1, 'pt', 'Gastrointestinal haemorrhage', 'pattern', r'gastro-?intestinal (?:bleed(?:ing)?|haemorrhage|hemorrhage)|gi bleed(?:ing)?|black (?:tarry )?stools?|mela?ena|blood in (?:the )?stools?'),
        named_struct('tier', 1, 'pt', 'Pneumonia',                 'pattern', r'(?:community[\s-]acquired )?pneumonia|chest infection'),
        named_struct('tier', 1, 'pt', 'Colitis',                   'pattern', r'(?:immune[\s-]mediated )?colitis'),
        named_struct('tier', 1, 'pt', 'Pneumonitis',               'pattern', r'pneumonitis'),
        named_struct('tier', 1, 'pt', 'Neutropenia',               'pattern', r'(?:severe |febrile )?neutropenia|low neutrophils?(?: count)?'),
        named_struct('tier', 1, 'pt', 'Thrombocytopenia',          'pattern', r'thrombocytopenia|low platelets?(?: count)?'),
        named_struct('tier', 1, 'pt', 'Hepatic enzyme increased',  'pattern', r'(?:elevated|raised|increased) (?:liver enzymes|alt|ast|transaminases)|hepatitis'),
        named_struct('tier', 1, 'pt', 'Seizure',                   'pattern', r'seizures?|convulsions?'),
        named_struct('tier', 1, 'pt', 'Anaphylactic reaction',     'pattern', r'anaphyla(?:xis|ctic reaction)'),
        named_struct('tier', 1, 'pt', 'Injection site reaction',   'pattern', r'injection site (?:reaction|redness|swelling|pain)'),
        named_struct('tier', 2, 'pt', 'Diarrhoea',                 'pattern', r'(?:severe |watery )?diarrh(?:o)?ea'),
        named_struct('tier', 2, 'pt', 'Rash',                      'pattern', r'(?:itchy |skin |maculopapular )?rash'),
        named_struct('tier', 2, 'pt', 'Dizziness',                 'pattern', r'dizz(?:y|iness)'),
        named_struct('tier', 2, 'pt', 'Insomnia',                  'pattern', r'insomnia|trouble sleeping|unable to sleep|difficulty sleeping'),
        named_struct('tier', 2, 'pt', 'Nausea',                    'pattern', r'nausea|nauseous'),
        named_struct('tier', 2, 'pt', 'Vomiting',                  'pattern', r'vomiting'),
        named_struct('tier', 2, 'pt', 'Headache',                  'pattern', r'headaches?'),
        named_struct('tier', 2, 'pt', 'Fatigue',                   'pattern', r'fatigue|tiredness'),
        named_struct('tier', 2, 'pt', 'Pyrexia',                   'pattern', r'fever|pyrexia'),
        named_struct('tier', 2, 'pt', 'Dyspnoea',                  'pattern', r'breathless(?:ness)?|shortness of breath|dyspno?ea'),
        named_struct('tier', 2, 'pt', 'Abdominal pain',            'pattern', r'abdominal (?:pain|cramps?)'),
        named_struct('tier', 2, 'pt', 'Epistaxis',                 'pattern', r'nose ?bleeds?|epistaxis'),
        named_struct('tier', 2, 'pt', 'Contusion',                 'pattern', r'bruis(?:ing|es)')
      ),
      e -> named_struct(
             'tier', e.tier,
             'pos', regexp_instr(d.text_affirmed, concat('(?i)', e.pattern)),
             'verbatim', regexp_extract(d.text_affirmed, concat('(?i)', e.pattern), 0),
             'pt', e.pt)),
      m -> m.pos > 0)) AS event_match
  FROM docs d
),
tokens AS (
  SELECT m.*,
    upper(nullif(regexp_extract(raw_text, r'(?i)\bAE-\d{4}-\d{4}\b', 0), '')) AS case_ref,
    CASE WHEN raw_text RLIKE r'(?i)follow[\s-]?up\s+(?:report|information|info)|report\s*type\s*:\s*follow|update\s+(?:on|to|for)\s+case|additional\s+information\s+(?:for|on|regarding)\s+case'
         THEN 'follow_up' ELSE 'initial' END AS report_type,
    regexp_extract(
      regexp_extract(raw_text, r'(?im)^\s*(?:date|call date|received(?: date)?|date received|report date|submitted)\s*:\s*(.+)', 1),
      concat('(?i)', date_rx), 1) AS received_token,
    coalesce(
      nullif(regexp_extract(raw_text, concat(r'(?i)\bonset(?:\s+date)?\s*:\s*', date_rx), 1), ''),
      nullif(regexp_extract(raw_text, concat(r'(?i)\b(?:developed|began|noticed|experienced|presented|since)\b[^.\n]{0,80}?', date_rx), 1), ''),
      nullif(regexp_extract(raw_text, concat('(?i)', date_rx, r'[^.\n]{0,40}?\b(?:developed|began|noticed|presented)\b'), 1), '')
    ) AS onset_token,
    coalesce(
      nullif(regexp_extract(raw_text, r'(?i)\baged?\s*[:\-]?\s*(\d{1,3})\b', 1), ''),
      nullif(regexp_extract(raw_text, r'(?i)\b(\d{1,3})[\s-]*(?:years?|yrs?)[\s-]*old\b', 1), ''),
      nullif(regexp_extract(raw_text, r'(?i)\b(\d{1,3})\s*(?:y/o|yo|yrs?)\b', 1), '')
    ) AS age_token,
    nullif(regexp_extract(raw_text, r'(?i)\b(?:sex|gender)\s*:\s*(male|female|m|f)\b', 1), '') AS sex_label,
    regexp_instr(raw_text, r'(?i)\b(?:female|woman|lady|girl|mother|wife|daughter|sister|grandmother)\b') AS female_pos,
    regexp_instr(raw_text, r'(?i)\b(?:male|man|gentleman|boy|father|husband|son|brother|grandfather)\b') AS male_pos,
    coalesce(
      nullif(regexp_extract(raw_text, r'(?i:\binitials)\s*[:\-]?\s*([A-Z]\.?\s?[A-Z]\.?)(?![a-z])', 1), ''),
      nullif(regexp_extract(raw_text, r'(?i:\b(?:patient|pt))\.?\s*[:\-]?\s*\(?([A-Z]\.\s?[A-Z]\.)', 1), '')
    ) AS initials_token,
    coalesce(
      nullif(regexp_extract(regexp_extract(raw_text, r'(?i)\bdose\s*:\s*([^\n]+)', 1), concat(r'(?i)\b', dose_rx), 0), ''),
      nullif(regexp_extract(raw_text, concat(r'(?i)\b(?:', product_match.product, '|', product_match.generic, r')\b[^\n]{0,60}?\b(', dose_rx, ')'), 1), '')
    ) AS dose_text,
    nullif(regexp_extract(raw_text, r'(?i)\b(?:reporter(?:\s+type)?|caller|reported by)\s*:\s*([^\n]+)', 1), '') AS reporter_label,
    CASE WHEN raw_text RLIKE r'(?i)\boutcome\s*:'
         THEN regexp_extract(raw_text, r'(?i)\boutcome\s*:\s*([^\n.;]+)', 1)
         ELSE raw_text END AS outcome_source
  FROM matched m
),
typed AS (
  SELECT t.*,
    coalesce(
      CASE
        WHEN received_token RLIKE r'^\d{4}-\d{2}-\d{2}$'   THEN to_date(try_to_timestamp(received_token, 'yyyy-MM-dd'))
        WHEN received_token RLIKE r'^\d{1,2}/\d{1,2}/\d{4}$' THEN to_date(try_to_timestamp(received_token, 'd/M/yyyy'))
        WHEN received_token RLIKE r'^\d{1,2}\s+[A-Za-z]'     THEN to_date(try_to_timestamp(
               concat_ws(' ', regexp_extract(received_token, r'^(\d{1,2})', 1),
                              substr(regexp_extract(received_token, r'([A-Za-z]+)', 1), 1, 3),
                              regexp_extract(received_token, r'(\d{4})$', 1)), 'd MMM yyyy'))
      END,
      to_date(ingested_at)) AS received_date,
    CASE
      WHEN onset_token RLIKE r'^\d{4}-\d{2}-\d{2}$'   THEN to_date(try_to_timestamp(onset_token, 'yyyy-MM-dd'))
      WHEN onset_token RLIKE r'^\d{1,2}/\d{1,2}/\d{4}$' THEN to_date(try_to_timestamp(onset_token, 'd/M/yyyy'))
      WHEN onset_token RLIKE r'^\d{1,2}\s+[A-Za-z]'     THEN to_date(try_to_timestamp(
             concat_ws(' ', regexp_extract(onset_token, r'^(\d{1,2})', 1),
                            substr(regexp_extract(onset_token, r'([A-Za-z]+)', 1), 1, 3),
                            regexp_extract(onset_token, r'(\d{4})$', 1)), 'd MMM yyyy'))
    END AS onset_date,
    CASE WHEN try_cast(age_token AS INT) BETWEEN 0 AND 120 THEN try_cast(age_token AS INT) END AS patient_age,
    CASE
      WHEN sex_label IS NOT NULL THEN upper(left(sex_label, 1))
      WHEN female_pos > 0 AND (male_pos = 0 OR female_pos < male_pos) THEN 'F'
      WHEN male_pos > 0 THEN 'M'
    END AS patient_sex,
    CASE WHEN initials_token IS NOT NULL
         THEN concat(concat_ws('.', regexp_extract_all(initials_token, '([A-Z])', 1)), '.') END AS patient_initials,
    CASE
      WHEN reporter_label IS NOT NULL THEN
        CASE
          WHEN reporter_label RLIKE r'(?i)pharmacist' THEN 'Pharmacist'
          WHEN reporter_label RLIKE r'(?i)\bnurse\b' THEN 'Nurse'
          WHEN reporter_label RLIKE r'(?i)\bDr\.?\s|physician|doctor|cardiologist|oncologist|rheumatologist|neurologist|ha?ematologist|consultant|\bMD\b|\bGP\b' THEN 'Physician'
          WHEN reporter_label RLIKE r'(?i)\bconsumer\b|\bpatient\b|\bmy (?:mother|father|husband|wife|son|daughter|sister|brother)\b' THEN 'Consumer'
          ELSE 'Other'
        END
      WHEN raw_text RLIKE r'(?i)\bconsumer\b|\bI (?:have been|was|am) (?:taking|on|given)\b|\bcaller is the patient\b|\bmy (?:mother|father|husband|wife|son|daughter|sister|brother)\b' THEN 'Consumer'
      WHEN raw_text RLIKE r'(?i)pharmacist' THEN 'Pharmacist'
      WHEN raw_text RLIKE r'(?i)\bnurse\b' THEN 'Nurse'
      WHEN raw_text RLIKE r'(?i)\bDr\.?\s|physician|doctor|cardiologist|oncologist|rheumatologist|neurologist|ha?ematologist|consultant|\bMD\b|\bGP\b' THEN 'Physician'
    END AS reporter_type,
    CASE
      WHEN raw_text RLIKE r'(?i)\b(?:india|hyderabad|mumbai|pune|bengaluru|bangalore|chennai|delhi|kolkata)\b' THEN 'India'
      WHEN raw_text RLIKE r'(?i)\b(?:germany|munich|berlin)\b' THEN 'Germany'
      WHEN raw_text RLIKE r'(?i)\b(?:united kingdom|london)\b' THEN 'United Kingdom'
      WHEN raw_text RLIKE r'(?i)\b(?:united states|boston|new york)\b' THEN 'United States'
    END AS reporter_country,
    filter(array(
      CASE WHEN text_affirmed RLIKE r'(?i)\b(?:died|death|deceased|passed away|fatal)\b' THEN 'Death' END,
      CASE WHEN text_affirmed RLIKE r'(?i)life[\s-]threatening' THEN 'Life-threatening' END,
      CASE WHEN text_affirmed RLIKE r'(?i)hospitali[sz](?:ed|ation)|admitted (?:to|in)(?:to)? (?:the )?(?:hospital|icu|ward)|admission to (?:the )?hospital|(?:remains|remained|still|was|is) in hospital' THEN 'Hospitalization' END,
      CASE WHEN text_affirmed RLIKE r'(?i)disabilit(?:y|ies)|incapacitat' THEN 'Disability' END,
      CASE WHEN text_affirmed RLIKE r'(?i)congenital anomal|birth defect' THEN 'Congenital anomaly' END,
      CASE WHEN text_affirmed RLIKE r'(?i)medically important|important medical event' THEN 'Medically important' END
    ), c -> c IS NOT NULL) AS seriousness_criteria,
    CASE
      WHEN outcome_source RLIKE r'(?i)\b(?:died|fatal|passed away|deceased)\b' THEN 'Fatal'
      WHEN outcome_source RLIKE r'(?i)recovered with (?:sequelae|lasting)' THEN 'Recovered with sequelae'
      WHEN outcome_source RLIKE r'(?i)not (?:yet )?(?:recovered|resolved)|unresolved|still (?:ongoing|present|there)|(?:symptoms?|event|rash|reaction) (?:is |are )?(?:still )?ongoing|persist(?:s|ing|ent)?' THEN 'Not recovered'
      WHEN outcome_source RLIKE r'(?i)\b(?:recovering|improving|resolving|getting better)\b' THEN 'Recovering'
      WHEN outcome_source RLIKE r'(?i)\b(?:fully recovered|recovered|resolved|subsided)\b' THEN 'Recovered'
    END AS outcome
  FROM tokens t
)
SELECT
  sha256, file_name, file_path, ingested_at,
  case_ref,
  coalesce(case_ref,
           CASE WHEN report_type = 'initial'
                THEN concat('AE-', cast(year(received_date) AS STRING), '-',
                            cast(9000 + pmod(xxhash64(sha256), 1000) AS STRING)) END) AS case_id,
  report_type,
  CASE WHEN report_type = 'initial' THEN 0 ELSE 1 END AS report_order,
  received_date, onset_date, reporter_type, reporter_country,
  patient_initials, patient_age, patient_sex,
  product_match.product AS suspect_drug, product_match.generic AS drug_generic,
  product_match.area AS therapeutic_area, dose_text,
  event_match.verbatim AS event_verbatim, event_match.pt AS event_pt,
  seriousness_criteria, outcome
FROM typed;


-- -----------------------------------------------------------------------------------------------------
-- SILVER (2/3): valid reports. Expectations replace the hand-written dq_reasons of notebook 01.
--   ON VIOLATION DROP ROW   -> row is kept out of this table (it lands in silver_quarantine below)
--   ON VIOLATION FAIL UPDATE-> stop the pipeline (a broken extractor must never write garbage)
--   no ON VIOLATION clause  -> warn only: row kept, violation counted in the pipeline event log
-- -----------------------------------------------------------------------------------------------------
CREATE OR REFRESH STREAMING TABLE silver_ae_reports (
  CONSTRAINT valid_report_type     EXPECT (report_type IN ('initial', 'follow_up'))                     ON VIOLATION FAIL UPDATE,
  CONSTRAINT has_case_id           EXPECT (case_id IS NOT NULL)                                          ON VIOLATION DROP ROW,
  CONSTRAINT valid_product         EXPECT (report_type = 'follow_up' OR suspect_drug IS NOT NULL)        ON VIOLATION DROP ROW,
  CONSTRAINT valid_event           EXPECT (report_type = 'follow_up' OR event_pt IS NOT NULL)            ON VIOLATION DROP ROW,
  CONSTRAINT identifiable_patient  EXPECT (report_type = 'follow_up' OR patient_initials IS NOT NULL
                                          OR patient_age IS NOT NULL OR patient_sex IS NOT NULL)        ON VIOLATION DROP ROW,
  CONSTRAINT identifiable_reporter EXPECT (report_type = 'follow_up' OR reporter_type IS NOT NULL)       ON VIOLATION DROP ROW,
  CONSTRAINT onset_before_receipt  EXPECT (onset_date IS NULL OR onset_date <= received_date)
)
COMMENT 'Validated adverse-event reports (ICH E2D minimum criteria), input to the case SCD2.'
TBLPROPERTIES ('quality' = 'silver')
AS SELECT
  sha256, file_name, ingested_at, case_id, report_type, report_order, received_date, onset_date,
  reporter_type, reporter_country, patient_initials, patient_age, patient_sex,
  suspect_drug, drug_generic, therapeutic_area, dose_text, event_verbatim, event_pt,
  -- NULL (not an empty array) when a report says nothing, so IGNORE NULL UPDATES keeps the old value
  CASE WHEN size(seriousness_criteria) > 0 THEN seriousness_criteria END AS seriousness_criteria,
  CASE WHEN size(seriousness_criteria) > 0 THEN true
       WHEN report_type = 'initial' THEN false END AS is_serious,
  outcome
FROM STREAM(silver_extracted);


-- -----------------------------------------------------------------------------------------------------
-- SILVER (3/3): quarantine. Exactly the rows the DROP ROW expectations reject, with readable reasons.
-- -----------------------------------------------------------------------------------------------------
CREATE OR REFRESH STREAMING TABLE silver_quarantine
COMMENT 'Reports that fail the ICH E2D minimum criteria. Parked for human review, never silently dropped.'
TBLPROPERTIES ('quality' = 'silver')
AS SELECT * FROM (
  SELECT
    sha256, file_name, case_id, report_type, suspect_drug, event_pt, ingested_at,
    filter(array(
      CASE WHEN case_id IS NULL THEN 'No case reference' END,
      CASE WHEN report_type = 'initial' AND suspect_drug IS NULL
           THEN 'ICH E2D minimum criteria - no suspect product found in the product master' END,
      CASE WHEN report_type = 'initial' AND event_pt IS NULL
           THEN 'ICH E2D minimum criteria - no adverse event term recognised' END,
      CASE WHEN report_type = 'initial' AND patient_initials IS NULL AND patient_age IS NULL AND patient_sex IS NULL
           THEN 'ICH E2D minimum criteria - no identifiable patient (initials, age or sex)' END,
      CASE WHEN report_type = 'initial' AND reporter_type IS NULL
           THEN 'ICH E2D minimum criteria - no identifiable reporter' END
    ), r -> r IS NOT NULL) AS dq_reasons
  FROM STREAM(silver_extracted)
)
WHERE size(dq_reasons) > 0;


-- -----------------------------------------------------------------------------------------------------
-- GOLD: SCD Type 2 case history, declaratively.
--   KEYS (case_id)        -> one entity per case
--   SEQUENCE BY           -> business order: initial report first, then received date; arrival order
--                            does not matter, so a follow-up that lands BEFORE its initial report
--                            (sample 09) is placed after it. No orphan quarantine is needed here.
--   IGNORE NULL UPDATES   -> a follow-up that does not mention the dose keeps the old dose
--                            (= the forward fill done with last(col, true) in notebook 01)
--   TRACK HISTORY ON ...  -> only business columns create a new version; a re-sent document with the
--                            same facts (sample 05) updates lineage columns in place (= row_hash check)
-- The table gets __START_AT / __END_AT columns; __END_AT IS NULL marks the current version.
--
-- Newer releases call this AUTO CDC (same semantics, APPLY CHANGES still accepted):
--   CREATE FLOW ae_case_cdc AS AUTO CDC INTO gold_ae_case_history
--   FROM STREAM(silver_ae_reports) KEYS (case_id) IGNORE NULL UPDATES
--   SEQUENCE BY STRUCT(report_order, received_date, ingested_at, file_name)
--   COLUMNS * EXCEPT (sha256) STORED AS SCD TYPE 2
--   TRACK HISTORY ON * EXCEPT (file_name, ingested_at, received_date, report_type, report_order);
--
-- Out-of-order arrival (tested): follow-up 09 lands before its initial report 10, yet SEQUENCE BY puts
-- 10 first (v1, received 18 Nov) and 09 second (v2, 21 Nov); IGNORE NULL UPDATES keeps the fields
-- that 09 does not mention (patient, product) from the initial report.
-- -----------------------------------------------------------------------------------------------------
CREATE OR REFRESH STREAMING TABLE gold_ae_case_history
COMMENT 'SCD Type 2: every version of every case, with __START_AT / __END_AT validity.'
TBLPROPERTIES ('quality' = 'gold');

APPLY CHANGES INTO gold_ae_case_history
FROM STREAM(silver_ae_reports)
KEYS (case_id)
IGNORE NULL UPDATES
SEQUENCE BY STRUCT(report_order, received_date, ingested_at, file_name)
COLUMNS * EXCEPT (sha256)
STORED AS SCD TYPE 2
TRACK HISTORY ON * EXCEPT (file_name, ingested_at, received_date, report_type, report_order);


-- -----------------------------------------------------------------------------------------------------
-- GOLD: current state per case (what notebook 01 maintains with MERGE).
-- APPLY CHANGES takes the latest non-null value per column; seriousness must ACCUMULATE (a case never
-- becomes less serious), so the criteria are unioned over all versions here.
-- -----------------------------------------------------------------------------------------------------
CREATE OR REFRESH MATERIALIZED VIEW gold_ae_case
COMMENT 'Current state of each case (SCD Type 1 view of the history) with accumulated seriousness.'
TBLPROPERTIES ('quality' = 'gold')
AS
WITH criteria AS (
  SELECT case_id,
         array_sort(array_distinct(flatten(collect_list(
           coalesce(seriousness_criteria, CAST(array() AS ARRAY<STRING>)))))) AS seriousness_criteria,
         min(received_date) AS first_received,
         min(CASE WHEN seriousness_criteria IS NOT NULL THEN received_date END) AS serious_since
  FROM gold_ae_case_history
  GROUP BY case_id
)
SELECT h.case_id, h.suspect_drug, h.drug_generic, h.therapeutic_area, h.event_pt, h.event_verbatim,
       h.onset_date, h.patient_initials, h.patient_age, h.patient_sex, h.dose_text,
       h.reporter_type, h.reporter_country, h.outcome,
       c.seriousness_criteria, size(c.seriousness_criteria) > 0 AS is_serious,
       c.first_received, c.serious_since, h.received_date AS last_received
FROM gold_ae_case_history h
JOIN criteria c ON c.case_id = h.case_id
WHERE h.__END_AT IS NULL;


CREATE OR REFRESH MATERIALIZED VIEW gold_cases_by_product
COMMENT 'Case counts per product (dashboard / signal-detection input).'
AS SELECT suspect_drug AS product, therapeutic_area,
          count(*)               AS cases,
          count_if(is_serious)   AS serious_cases
FROM gold_ae_case
GROUP BY suspect_drug, therapeutic_area;


CREATE OR REFRESH MATERIALIZED VIEW gold_regulatory_clock
COMMENT 'Serious cases must reach regulators within 15 calendar days of the day they became serious.'
AS SELECT case_id, suspect_drug, event_pt, is_serious, first_received, serious_since,
          CASE WHEN is_serious THEN date_add(serious_since, 15) END                  AS expedited_due_date,
          CASE WHEN is_serious THEN 'Expedited (15-day)' ELSE 'Periodic report' END AS reporting_route
FROM gold_ae_case;
