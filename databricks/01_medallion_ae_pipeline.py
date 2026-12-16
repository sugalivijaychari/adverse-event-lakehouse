# Databricks notebook source
# MAGIC %md
# MAGIC # Adverse Event Intake Lakehouse - Medallion pipeline with Delta Lake
# MAGIC
# MAGIC Unstructured pharmacovigilance reports (emails, call-centre logs, PDF forms, portal messages, faxes)
# MAGIC are turned into governed, versioned **case records**. This is the same pipeline as the FastAPI + PostgreSQL
# MAGIC app in this repo, shown at lakehouse scale on **Databricks Free Edition** (serverless compute, Unity Catalog).
# MAGIC
# MAGIC | What this notebook demonstrates | Section |
# MAGIC |---|---|
# MAGIC | Medallion architecture: Bronze (raw) -> Silver (typed, validated) -> Gold (business) | all |
# MAGIC | Auto Loader incremental ingestion, exactly-once through a checkpoint | 3 |
# MAGIC | Data-quality rules (ICH E2D minimum criteria) with a quarantine table, never silent drops | 4 |
# MAGIC | SCD Type 2 case history built with window functions (follow-up reports = CDC updates) | 5 |
# MAGIC | Idempotent Delta `MERGE` upsert into the current-state table | 6 |
# MAGIC | Change Data Feed and time travel | 7 |
# MAGIC
# MAGIC ```
# MAGIC  SOURCES                    BRONZE                         SILVER                              GOLD
# MAGIC  email, call-centre log     landing volume (raw files)     silver_extracted                    gold_ae_case_history (SCD2)
# MAGIC  PDF form, portal, fax -->     | Auto Loader         -->     (regex + dictionaries)      -->      | current version per case
# MAGIC                             bronze_raw_documents             |-- valid --> silver_ae_reports      v  Delta MERGE
# MAGIC                                | dedup on sha256             '-- fails --> silver_quarantine   gold_ae_case (Change Data Feed on)
# MAGIC                             bronze_dedup                                                         | aggregates
# MAGIC                                                                                               gold_cases_by_product
# MAGIC                                                                                               gold_regulatory_clock
# MAGIC ```
# MAGIC
# MAGIC All data is **synthetic** and every product name is **fictional**.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Setup
# MAGIC
# MAGIC Widgets are the notebook's parameters (a Job can pass them too):
# MAGIC * `catalog` / `schema` - where everything is created (Free Edition default catalog: `workspace`).
# MAGIC * `batch` - which source files to land: `1`, `2` or `all`. Demo flow: run with `1`, then with `2`.
# MAGIC * `reset` - `true` drops **only this notebook's own** tables/views and clears its volume folders, so the
# MAGIC   demo starts from zero. It never drops the schema (other tables, e.g. the app's `app_*` tables, are untouched).
# MAGIC   Set it back to `false` afterwards.
# MAGIC
# MAGIC `USE CATALOG` / `USE SCHEMA` make every SQL statement below resolve to `<catalog>.<schema>`; Python API calls
# MAGIC use the fully qualified name `FQ`. Raw files and streaming checkpoints live in **Unity Catalog volumes**
# MAGIC (no DBFS root on serverless).

# COMMAND ----------

from pyspark.sql import functions as F

dbutils.widgets.text("catalog", "workspace", "Catalog")
dbutils.widgets.text("schema", "ae_lakehouse", "Schema")
dbutils.widgets.dropdown("batch", "all", ["1", "2", "all"], "Batch to land")
dbutils.widgets.dropdown("reset", "false", ["false", "true"], "Reset demo")

catalog = dbutils.widgets.get("catalog").strip()
schema = dbutils.widgets.get("schema").strip()
FQ = f"{catalog}.{schema}"  # fully qualified prefix for Python API calls

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {FQ} COMMENT 'Adverse Event Intake Lakehouse demo (synthetic data)'")
spark.sql(f"USE CATALOG {catalog}")
spark.sql(f"USE SCHEMA {schema}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {FQ}.landing COMMENT 'Raw files dropped by source systems'")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {FQ}.checkpoints COMMENT 'Streaming checkpoints and Auto Loader state'")

LANDING_PATH = f"/Volumes/{catalog}/{schema}/landing/ae_documents"
CHECKPOINT_PATH = f"/Volumes/{catalog}/{schema}/checkpoints/bronze_raw_documents"

print(f"Working in {FQ}")
print(f"Landing folder : {LANDING_PATH}")
print(f"Checkpoint     : {CHECKPOINT_PATH}")

# COMMAND ----------

# Reset = drop ONLY the objects this notebook creates (explicit list, never DROP SCHEMA ... CASCADE).
NOTEBOOK_VIEWS = ["bronze_dedup", "gold_regulatory_clock"]
NOTEBOOK_TABLES = [
    "bronze_raw_documents", "ref_products", "ref_event_terms",
    "silver_extracted", "silver_validated", "silver_ae_reports", "silver_quarantine",
    "gold_ae_case_history", "gold_ae_case", "gold_cases_by_product",
]

if dbutils.widgets.get("reset") == "true":
    for v in NOTEBOOK_VIEWS:
        spark.sql(f"DROP VIEW IF EXISTS {FQ}.{v}")
    for t in NOTEBOOK_TABLES:
        spark.sql(f"DROP TABLE IF EXISTS {FQ}.{t}")
    # Files and checkpoint must go together with the Bronze table, otherwise Auto Loader
    # would remember the files and skip them.
    for path in (LANDING_PATH, CHECKPOINT_PATH):
        try:
            dbutils.fs.rm(path, True)
        except Exception:
            pass  # folder did not exist yet
    print("RESET done: notebook tables, landed files and checkpoint removed. Set the 'reset' widget back to false.")
else:
    print("reset=false: keeping tables, files and checkpoint (incremental mode).")

dbutils.fs.mkdirs(LANDING_PATH)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Land raw documents (simulated source systems)
# MAGIC
# MAGIC The 10 sample documents from `samples/` are embedded verbatim (the PDF form as its extracted text). Each source
# MAGIC system drops files into the landing volume. Two batches show **incremental** ingestion:
# MAGIC
# MAGIC | Batch | Files | Story |
# MAGIC |---|---|---|
# MAGIC | 1 | 01, 02, 03, 04, 05, 08, 09 | initial reports, a re-sent call log (05), a report with no product (08), a follow-up that arrives **before** its initial report (09) |
# MAGIC | 2 | 06, 07, 10 + an exact duplicate of 01 | two follow-ups (CDC updates), the missing initial for 09, and a mail-gateway re-delivery |
# MAGIC
# MAGIC A file that is already in the folder is not written again (a source drops each file once).

# COMMAND ----------

# Sample documents, copied verbatim from ../samples (03 = text content of the PDF form).
DOCS = {
    "01_email_initial_cardiolix.eml": """From: Dr. Ananya Rao <ananya.rao@cityhospital.example>
To: drug.safety@pharma.example
Date: Wed, 04 Nov 2026 10:15:00 +0530
Subject: Adverse event report - Ref AE-2026-0142 - GI bleeding on Cardiolix
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"

Dear Drug Safety team,

I am a consultant cardiologist at a hospital in Hyderabad, India, and I am writing to report a suspected adverse reaction (intake ref AE-2026-0142).

Patient initials: R.K., a 67-year-old man with atrial fibrillation, was started on Cardiolix (velaprazine) 5 mg twice daily on 12 October 2026.
On 2 November 2026 he developed black tarry stools and weakness. He was admitted to hospital the same day with a gastrointestinal bleed; haemoglobin was 8.2 g/dL and he received two units of packed red cells. Cardiolix was withheld.

At the time of writing he is clinically stable and improving.

Regards,
Dr. Ananya Rao
Consultant Cardiologist
""",
    "02_call_center_initial_oncovira.txt": """MEDICAL INFORMATION CALL CENTRE - CALL LOG
Call date: 30/10/2026 14:22
Agent: CC-117
Intake ref: AE-2026-0143
Caller: Oncology nurse (on behalf of treating physician), Pune, India

Notes:
Caller reports pt S.M., 58 yo female on Oncovira (trastelimab) 200 mg every 3 weeks for lung cancer, cycle 4 given 20/10/2026.
Pt developed severe diarrhoea with abdominal cramps from 27/10/2026, approx 6-7 stools/day.
Managed as outpatient with oral steroids, not hospitalised.
Symptoms still ongoing at time of call.
Caller asked about restarting treatment - referred to treating oncologist.
""",
    "03_pdf_form_hemavance.txt": """SUSPECT ADVERSE REACTION REPORT (CIOMS-style form)
Intake ref: AE-2026-0144
Report date: 2026-11-06
Reporter: Pharmacist, Munich, Germany
Report type: Initial

1. PATIENT
Patient initials: A.P.
Age: 45
Sex: F

2. SUSPECT PRODUCT
Product: Hemavance (rexolutide)
Dose: 10 mg/kg every 2 weeks
Route: IV

3. REACTION
Reaction description: Severe neutropenia (absolute neutrophil count 0.4 x10^9/L)
detected on routine blood test.
Onset date: 2026-11-01
Seriousness: Medically important event
Outcome: Recovered
""",
    "04_portal_message_neurexa.txt": """PATIENT SUPPORT PORTAL - SECURE MESSAGE
Submitted: 2026-11-12 09:40
Channel: patient portal

Hello, I have been taking Neurexa 50 mg once daily for my anxiety since the end of September. I'm a 34 year old woman from Bengaluru.
Since about 8 November 2026 I have been feeling very dizzy, especially when I stand up, and I have trouble sleeping most nights.
I have not been to hospital. The dizziness is still there today. Is this a known side effect?
""",
    "05_call_center_resent_oncovira.txt": """MEDICAL INFORMATION CALL CENTRE - CALL LOG (re-sent after system outage)
Call date: 30/10/2026 14:22
Agent: CC-117
Intake ref: AE-2026-0143
Caller: Oncology nurse, Pune, India

Notes:
Pt S.M., 58 yo female, on Oncovira (trastelimab) 200 mg every 3 weeks.
Pt developed severe diarrhoea with abdominal cramps from 27/10/2026.
Not hospitalised; managed with oral steroids.
Symptoms still ongoing at time of call.
""",
    "06_email_followup_cardiolix.eml": """From: Dr. Ananya Rao <ananya.rao@cityhospital.example>
To: drug.safety@pharma.example
Date: Mon, 16 Nov 2026 18:05:00 +0530
Subject: Follow-up information for case AE-2026-0142
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"

Dear Drug Safety team,

Please find follow-up information for case AE-2026-0142 (R.K., Cardiolix).

On review of the admission notes, his haemoglobin had dropped to 6.1 g/dL on arrival and the bleed was assessed as life-threatening. Endoscopy showed a duodenal ulcer, which was treated.
He was discharged on 9 November 2026 and has fully recovered. Cardiolix has been permanently discontinued.

Regards,
Dr. Ananya Rao
""",
    "07_call_center_followup_oncovira.txt": """MEDICAL INFORMATION CALL CENTRE - CALL LOG
Call date: 18/11/2026 11:05
Agent: CC-204
Intake ref: AE-2026-0143
Report type: Follow-up
Caller: Oncology nurse, Pune, India

Notes:
Follow-up report for case AE-2026-0143 (pt S.M.).
Diarrhoea worsened despite oral steroids; pt was admitted to hospital on 05/11/2026 with immune-mediated colitis and dehydration, treated with IV steroids.
Discharged 12/11/2026, now improving. Oncovira on hold.
""",
    "08_email_missing_product.eml": """From: Kavya Menon <kavya.menon@mail.example>
To: drug.safety@pharma.example
Date: Fri, 20 Nov 2026 21:30:00 +0530
Subject: Reaction to new medicine
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"

Hi,

My mother (72 years old) was given a new tablet by her doctor last week for her joints. Two days later she developed an itchy rash on her arms and face.
She does not remember the name of the medicine and the strip was thrown away. The rash is slowly improving.

Thanks,
Kavya
""",
    "09_fax_followup_before_initial_immunora.txt": """AFFILIATE SAFETY DESK - FAX TRANSCRIPTION
Received: 21/11/2026
Report type: Follow-up
Intake ref: AE-2026-0199
Reporter: Physician (rheumatologist), Chennai, India

Follow-up information for case AE-2026-0199.
Chest X-ray confirmed right lower lobe pneumonia. The patient was transferred to the intensive care unit on 20/11/2026 and the event is now considered life-threatening.
Patient remains in hospital on IV antibiotics; Immunora (selumacept) interrupted.
Outcome: not yet recovered.
""",
    "10_email_initial_immunora.eml": """From: Dr. Vikram Iyer <vikram.iyer@rheumaclinic.example>
To: drug.safety@pharma.example
Date: Wed, 18 Nov 2026 16:45:00 +0530
Subject: New adverse event report - Ref AE-2026-0199 - pneumonia on Immunora
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"

Dear colleagues,

I am a rheumatologist in Chennai, India reporting a serious adverse event (intake ref AE-2026-0199).

Patient initials: L.D., 61-year-old female with rheumatoid arthritis, receiving Immunora (selumacept) 125 mg subcutaneously once weekly since March 2026.
She presented with fever, productive cough and breathlessness on 15 November 2026 and was hospitalised with community-acquired pneumonia. Immunora has been interrupted.

She is currently receiving IV antibiotics and her condition is not yet resolved.

Best regards,
Dr. Vikram Iyer
""",
}

# COMMAND ----------

BATCHES = {
    "1": [
        "01_email_initial_cardiolix.eml",
        "02_call_center_initial_oncovira.txt",
        "03_pdf_form_hemavance.txt",
        "04_portal_message_neurexa.txt",
        "05_call_center_resent_oncovira.txt",
        "08_email_missing_product.eml",
        "09_fax_followup_before_initial_immunora.txt",
    ],
    "2": [
        "06_email_followup_cardiolix.eml",
        "07_call_center_followup_oncovira.txt",
        "10_email_initial_immunora.eml",
        "01_email_initial_cardiolix_redelivered.eml",  # identical bytes to 01 -> deduplicated in Bronze
    ],
}
DOCS["01_email_initial_cardiolix_redelivered.eml"] = DOCS["01_email_initial_cardiolix.eml"]

batch = dbutils.widgets.get("batch")
to_land = BATCHES["1"] + BATCHES["2"] if batch == "all" else BATCHES[batch]

already_landed = {f.name for f in dbutils.fs.ls(LANDING_PATH)}
for name in to_land:
    if name in already_landed:
        print(f"skip    {name}  (already landed)")
        continue
    dbutils.fs.put(f"{LANDING_PATH}/{name}", DOCS[name], overwrite=True)
    print(f"landed  {name}")

display(dbutils.fs.ls(LANDING_PATH))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. BRONZE - Auto Loader incremental ingestion
# MAGIC
# MAGIC * `cloudFiles` = **Auto Loader**. `wholetext` reads each file as **one row** (a document, not a line).
# MAGIC * The **checkpoint** records which files were already processed. Together with the transactional Delta sink
# MAGIC   this gives **exactly-once**: re-running this cell picks up only *new* files; nothing is ingested twice.
# MAGIC * `trigger(availableNow=True)` processes everything available and then stops - incremental batch, the trigger
# MAGIC   supported on serverless (schedule it with a Job for continuous intake).
# MAGIC * Bronze keeps the raw text plus lineage metadata: source file path, modification time, and a **sha256** content
# MAGIC   hash (the idempotency key used for deduplication).

# COMMAND ----------

raw_files = (
    spark.readStream.format("cloudFiles")
    .option("cloudFiles.format", "text")
    .option("wholetext", True)                         # one row per file
    .option("cloudFiles.schemaLocation", CHECKPOINT_PATH)
    .load(LANDING_PATH)
)

bronze = raw_files.select(
    F.col("value").alias("raw_text"),
    F.col("_metadata.file_path").alias("file_path"),
    F.col("_metadata.file_name").alias("file_name"),
    F.col("_metadata.file_size").alias("file_size"),
    F.col("_metadata.file_modification_time").alias("file_modification_time"),
    F.sha2(F.col("value"), 256).alias("sha256"),
    F.current_timestamp().alias("ingested_at"),
)

query = (
    bronze.writeStream
    .option("checkpointLocation", CHECKPOINT_PATH)
    .trigger(availableNow=True)
    .toTable(f"{FQ}.bronze_raw_documents")
)
query.awaitTermination()

print(f"bronze_raw_documents now holds {spark.table(f'{FQ}.bronze_raw_documents').count()} rows")

# COMMAND ----------

# MAGIC %sql
# MAGIC -- Bronze: raw, append-only, one row per landed file
# MAGIC SELECT file_name, left(sha256, 12) AS sha256_prefix, file_size, ingested_at, left(raw_text, 70) AS preview
# MAGIC FROM bronze_raw_documents
# MAGIC ORDER BY ingested_at, file_name

# COMMAND ----------

# MAGIC %md
# MAGIC ### Deduplication by content hash
# MAGIC Bronze stays append-only (it is the audit record of what arrived). Downstream layers read `bronze_dedup`, which keeps
# MAGIC the **first arrival** of each distinct content (`row_number() OVER (PARTITION BY sha256 ORDER BY ingested_at)`).
# MAGIC After batch 2, `01_email_initial_cardiolix_redelivered.eml` (same bytes as 01) shows up with 2 copies.
# MAGIC Sample 05 is *different bytes with the same facts* - it passes dedup and is handled later in Gold (no new version).

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE VIEW bronze_dedup AS
# MAGIC SELECT raw_text, file_path, file_name, file_size, file_modification_time, sha256, ingested_at
# MAGIC FROM (
# MAGIC   SELECT *,
# MAGIC          row_number() OVER (PARTITION BY sha256 ORDER BY ingested_at, file_path) AS rn
# MAGIC   FROM bronze_raw_documents
# MAGIC )
# MAGIC WHERE rn = 1;
# MAGIC
# MAGIC SELECT left(sha256, 12)                    AS sha256_prefix,
# MAGIC        count(*)                            AS copies,
# MAGIC        array_sort(collect_list(file_name)) AS landed_as
# MAGIC FROM bronze_raw_documents
# MAGIC GROUP BY sha256
# MAGIC ORDER BY copies DESC, landed_as

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. SILVER - extraction, standardisation, data quality
# MAGIC
# MAGIC ### Reference data
# MAGIC Two small Delta tables stand in for master data: a **product master** (brand, generic, therapeutic area) and an
# MAGIC **event dictionary** (a MedDRA-like stand-in: reporter's words -> preferred term, tier 1 = diagnosis,
# MAGIC tier 2 = symptom). Copied from `backend/app/reference_data.py`. In production these are governed UC tables
# MAGIC (product master, licensed MedDRA), so rules change without code changes.

# COMMAND ----------

PRODUCTS = [  # (brand, generic, therapeutic area) - all fictional
    ("Cardiolix", "velaprazine", "Cardiovascular"),
    ("Oncovira", "trastelimab", "Oncology"),
    ("Hemavance", "rexolutide", "Hematology"),
    ("Immunora", "selumacept", "Immunology"),
    ("Neurexa", "dexanoprine", "Neuroscience"),
]

EVENT_TERMS = [  # (regex on the reporter's words, preferred term, tier)
    (r"gastro-?intestinal (?:bleed(?:ing)?|haemorrhage|hemorrhage)|gi bleed(?:ing)?|black (?:tarry )?stools?|mela?ena|blood in (?:the )?stools?",
     "Gastrointestinal haemorrhage", 1),
    (r"(?:community[\s-]acquired )?pneumonia|chest infection", "Pneumonia", 1),
    (r"(?:immune[\s-]mediated )?colitis", "Colitis", 1),
    (r"pneumonitis", "Pneumonitis", 1),
    (r"(?:severe |febrile )?neutropenia|low neutrophils?(?: count)?", "Neutropenia", 1),
    (r"thrombocytopenia|low platelets?(?: count)?", "Thrombocytopenia", 1),
    (r"(?:elevated|raised|increased) (?:liver enzymes|alt|ast|transaminases)|hepatitis", "Hepatic enzyme increased", 1),
    (r"seizures?|convulsions?", "Seizure", 1),
    (r"anaphyla(?:xis|ctic reaction)", "Anaphylactic reaction", 1),
    (r"injection site (?:reaction|redness|swelling|pain)", "Injection site reaction", 1),
    (r"(?:severe |watery )?diarrh(?:o)?ea", "Diarrhoea", 2),
    (r"(?:itchy |skin |maculopapular )?rash", "Rash", 2),
    (r"dizz(?:y|iness)", "Dizziness", 2),
    (r"insomnia|trouble sleeping|unable to sleep|difficulty sleeping", "Insomnia", 2),
    (r"nausea|nauseous", "Nausea", 2),
    (r"vomiting", "Vomiting", 2),
    (r"headaches?", "Headache", 2),
    (r"fatigue|tiredness", "Fatigue", 2),
    (r"fever|pyrexia", "Pyrexia", 2),
    (r"breathless(?:ness)?|shortness of breath|dyspno?ea", "Dyspnoea", 2),
    (r"abdominal (?:pain|cramps?)", "Abdominal pain", 2),
    (r"nose ?bleeds?|epistaxis", "Epistaxis", 2),
    (r"bruis(?:ing|es)", "Contusion", 2),
]

(spark.createDataFrame(PRODUCTS, "product STRING, generic STRING, therapeutic_area STRING")
    .write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{FQ}.ref_products"))
(spark.createDataFrame(EVENT_TERMS, "pattern STRING, preferred_term STRING, tier INT")
    .write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{FQ}.ref_event_terms"))

display(spark.table(f"{FQ}.ref_products"))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Extraction in Spark SQL (built-in functions only, no Python UDFs)
# MAGIC A simplified SQL port of `backend/app/extraction/rules.py`:
# MAGIC
# MAGIC | Field | Technique |
# MAGIC |---|---|
# MAGIC | `case_ref` | `regexp_extract` of `AE-YYYY-NNNN`; documents without one get a **deterministic** id `AE-<year>-9xxx` from a hash of the content |
# MAGIC | `report_type` | follow-up phrases (`Report type: Follow-up`, `follow-up information ...`) via `RLIKE` |
# MAGIC | `received_date` | date on a labelled line (`Date:`, `Call date:`, `Received:`, `Report date:`, `Submitted:`), parsed with `try_to_timestamp` per format (dd/MM/yyyy, yyyy-MM-dd, RFC e-mail date); fallback = ingestion date ("day 0") |
# MAGIC | `suspect_drug` | join to `ref_products` with `RLIKE`, keep the **earliest** mention (`regexp_instr` + `row_number`) |
# MAGIC | `event_pt` | join to `ref_event_terms`, keep the best **tier**, then the earliest mention |
# MAGIC | `seriousness_criteria` | array of `RLIKE` checks, run on a **negation-masked** copy of the text (`not hospitalised` never counts) |
# MAGIC | patient, dose, outcome, reporter, country | labelled fields first, then free-text patterns |
# MAGIC
# MAGIC Raw string literals `r'...'` keep the regexes readable (no double escaping). `try_cast` / `try_to_timestamp`
# MAGIC return NULL instead of failing, which matters because serverless runs with ANSI SQL mode on.

# COMMAND ----------

spark.sql(r"""
CREATE OR REPLACE TABLE silver_extracted AS
WITH rx AS (
  -- shared patterns: a date token (3 formats) and a dose expression
  SELECT r'(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{4})' AS date_rx,
         r'\d+(?:\.\d+)?\s?(?:mg|mcg|g|ml|units?|iu)\b(?:/(?:kg|m2))?(?:\s+(?:orally|subcutaneously|intravenously|iv|sc|po)\b)?(?:\s+(?:once|twice|three times)?\s*(?:a day|daily|weekly|every \d+ (?:days|weeks)|bid|tid|od|qd)\b)?' AS dose_rx
),
docs AS (
  SELECT b.sha256, b.file_name, b.ingested_at, b.raw_text, rx.date_rx, rx.dose_rx,
         -- negation mask: blank out ~25 chars after a negation word (same clause)
         regexp_replace(b.raw_text,
           r'(?i)\b(?:no|not|never|denies|denied|without|negative for|did not|didn.t|wasn.t|was not)\b[^.;\n]{0,25}',
           ' [negated] ') AS text_affirmed
  FROM bronze_dedup b CROSS JOIN rx
),
product_match AS (            -- earliest mention of a brand or generic name
  SELECT sha256, product, generic, therapeutic_area
  FROM (
    SELECT d.sha256, p.product, p.generic, p.therapeutic_area,
           row_number() OVER (
             PARTITION BY d.sha256
             ORDER BY regexp_instr(d.raw_text, concat(r'(?i)\b(?:', p.product, '|', p.generic, r')\b'))
           ) AS rn
    FROM docs d
    JOIN ref_products p
      ON d.raw_text RLIKE concat(r'(?i)\b(?:', p.product, '|', p.generic, r')\b')
  )
  WHERE rn = 1
),
event_match AS (              -- best tier first (diagnosis before symptom), then earliest mention
  SELECT sha256, event_verbatim, event_pt
  FROM (
    SELECT d.sha256,
           regexp_extract(d.text_affirmed, concat('(?i)', e.pattern), 0) AS event_verbatim,
           e.preferred_term AS event_pt,
           row_number() OVER (
             PARTITION BY d.sha256
             ORDER BY e.tier, regexp_instr(d.text_affirmed, concat('(?i)', e.pattern))
           ) AS rn
    FROM docs d
    JOIN ref_event_terms e
      ON d.text_affirmed RLIKE concat('(?i)', e.pattern)
  )
  WHERE rn = 1
),
tokens AS (                   -- raw string tokens pulled out of the text
  SELECT
    d.sha256, d.file_name, d.ingested_at, d.raw_text, d.text_affirmed,
    pm.product, pm.generic, pm.therapeutic_area, em.event_verbatim, em.event_pt,
    upper(nullif(regexp_extract(d.raw_text, r'(?i)\bAE-\d{4}-\d{4}\b', 0), '')) AS case_ref,
    CASE WHEN d.raw_text RLIKE r'(?i)follow[\s-]?up\s+(?:report|information|info)|report\s*type\s*:\s*follow|update\s+(?:on|to|for)\s+case|additional\s+information\s+(?:for|on|regarding)\s+case'
         THEN 'follow_up' ELSE 'initial' END AS report_type,
    regexp_extract(
      regexp_extract(d.raw_text, r'(?im)^\s*(?:date|call date|received(?: date)?|date received|report date|submitted)\s*:\s*(.+)', 1),
      concat('(?i)', d.date_rx), 1) AS received_token,
    coalesce(
      nullif(regexp_extract(d.raw_text, concat(r'(?i)\bonset(?:\s+date)?\s*:\s*', d.date_rx), 1), ''),
      nullif(regexp_extract(d.raw_text, concat(r'(?i)\b(?:developed|began|noticed|experienced|presented|since)\b[^.\n]{0,80}?', d.date_rx), 1), ''),
      nullif(regexp_extract(d.raw_text, concat('(?i)', d.date_rx, r'[^.\n]{0,40}?\b(?:developed|began|noticed|presented)\b'), 1), '')
    ) AS onset_token,
    coalesce(
      nullif(regexp_extract(d.raw_text, r'(?i)\baged?\s*[:\-]?\s*(\d{1,3})\b', 1), ''),
      nullif(regexp_extract(d.raw_text, r'(?i)\b(\d{1,3})[\s-]*(?:years?|yrs?)[\s-]*old\b', 1), ''),
      nullif(regexp_extract(d.raw_text, r'(?i)\b(\d{1,3})\s*(?:y/o|yo|yrs?)\b', 1), '')
    ) AS age_token,
    nullif(regexp_extract(d.raw_text, r'(?i)\b(?:sex|gender)\s*:\s*(male|female|m|f)\b', 1), '') AS sex_label,
    regexp_instr(d.raw_text, r'(?i)\b(?:female|woman|lady|girl|mother|wife|daughter|sister|grandmother)\b') AS female_pos,
    regexp_instr(d.raw_text, r'(?i)\b(?:male|man|gentleman|boy|father|husband|son|brother|grandfather)\b') AS male_pos,
    coalesce(
      nullif(regexp_extract(d.raw_text, r'(?i:\binitials)\s*[:\-]?\s*([A-Z]\.?\s?[A-Z]\.?)(?![a-z])', 1), ''),
      nullif(regexp_extract(d.raw_text, r'(?i:\b(?:patient|pt))\.?\s*[:\-]?\s*\(?([A-Z]\.\s?[A-Z]\.)', 1), '')
    ) AS initials_token,
    coalesce(
      nullif(regexp_extract(regexp_extract(d.raw_text, r'(?i)\bdose\s*:\s*([^\n]+)', 1), concat(r'(?i)\b', d.dose_rx), 0), ''),
      -- otherwise: a dose written on the same line, shortly after a mention of the product
      nullif(regexp_extract(d.raw_text, concat(r'(?i)\b(?:', pm.product, '|', pm.generic, r')\b[^\n]{0,60}?\b(', d.dose_rx, ')'), 1), '')
    ) AS dose_text,
    nullif(regexp_extract(d.raw_text, r'(?i)\b(?:reporter(?:\s+type)?|caller|reported by)\s*:\s*([^\n]+)', 1), '') AS reporter_label,
    CASE WHEN d.raw_text RLIKE r'(?i)\boutcome\s*:'
         THEN regexp_extract(d.raw_text, r'(?i)\boutcome\s*:\s*([^\n.;]+)', 1)
         ELSE d.raw_text END AS outcome_source
  FROM docs d
  LEFT JOIN product_match pm ON pm.sha256 = d.sha256
  LEFT JOIN event_match   em ON em.sha256 = d.sha256
),
typed AS (                    -- tokens -> typed, standardised values
  SELECT t.*,
    coalesce(
      CASE  -- route each token to its own format: never a parse error, even in ANSI mode
        WHEN received_token RLIKE r'^\d{4}-\d{2}-\d{2}$'   THEN to_date(try_to_timestamp(received_token, 'yyyy-MM-dd'))
        WHEN received_token RLIKE r'^\d{1,2}/\d{1,2}/\d{4}$' THEN to_date(try_to_timestamp(received_token, 'd/M/yyyy'))
        WHEN received_token RLIKE r'^\d{1,2}\s+[A-Za-z]'     THEN to_date(try_to_timestamp(
               concat_ws(' ', regexp_extract(received_token, r'^(\d{1,2})', 1),
                              substr(regexp_extract(received_token, r'([A-Za-z]+)', 1), 1, 3),
                              regexp_extract(received_token, r'(\d{4})$', 1)), 'd MMM yyyy'))
      END,
      to_date(ingested_at)  -- fallback: day 0 = the day the company received the report
    ) AS received_date,
    received_token = '' AS received_date_inferred,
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
    CASE
      WHEN file_name RLIKE r'(?i)\.eml$' THEN 'email'
      WHEN file_name RLIKE r'(?i)pdf' THEN 'pdf_form'
      WHEN raw_text RLIKE r'(?i)call cent(?:re|er)|call log' THEN 'call_center'
      WHEN raw_text RLIKE r'(?i)portal' THEN 'patient_portal'
      WHEN raw_text RLIKE r'(?i)\bfax\b' THEN 'fax'
      ELSE 'other'
    END AS source_channel,
    -- ICH seriousness criteria, checked on the negation-masked text
    filter(array(
      CASE WHEN text_affirmed RLIKE r'(?i)\b(?:died|death|deceased|passed away|fatal)\b' THEN 'Death' END,
      CASE WHEN text_affirmed RLIKE r'(?i)life[\s-]threatening' THEN 'Life-threatening' END,
      CASE WHEN text_affirmed RLIKE r'(?i)hospitali[sz](?:ed|ation)|admitted (?:to|in)(?:to)? (?:the )?(?:hospital|icu|ward)|admission to (?:the )?hospital|(?:remains|remained|still|was|is) in hospital' THEN 'Hospitalization' END,
      CASE WHEN text_affirmed RLIKE r'(?i)disabilit(?:y|ies)|incapacitat' THEN 'Disability' END,
      CASE WHEN text_affirmed RLIKE r'(?i)congenital anomal|birth defect' THEN 'Congenital anomaly' END,
      CASE WHEN text_affirmed RLIKE r'(?i)medically important|important medical event' THEN 'Medically important' END
    ), c -> c IS NOT NULL) AS seriousness_criteria,
    CASE  -- first rule that matches wins (order matters: "not recovered" before "recovered")
      WHEN outcome_source RLIKE r'(?i)\b(?:died|fatal|passed away|deceased)\b' THEN 'Fatal'
      WHEN outcome_source RLIKE r'(?i)recovered with (?:sequelae|lasting)' THEN 'Recovered with sequelae'
      WHEN outcome_source RLIKE r'(?i)not (?:yet )?(?:recovered|resolved)|unresolved|still (?:ongoing|present|there)|(?:symptoms?|event|rash|reaction) (?:is |are )?(?:still )?ongoing|persist(?:s|ing|ent)?' THEN 'Not recovered'
      WHEN outcome_source RLIKE r'(?i)\b(?:recovering|improving|resolving|getting better)\b' THEN 'Recovering'
      WHEN outcome_source RLIKE r'(?i)\b(?:fully recovered|recovered|resolved|subsided)\b' THEN 'Recovered'
    END AS outcome
  FROM tokens t
)
SELECT
  sha256, file_name, source_channel, ingested_at,
  case_ref,
  coalesce(case_ref,
           CASE WHEN report_type = 'initial'   -- deterministic: same content -> same id on every replay
                THEN concat('AE-', cast(year(received_date) AS STRING), '-',
                            cast(9000 + pmod(xxhash64(sha256), 1000) AS STRING)) END) AS case_id,
  case_ref IS NULL AND report_type = 'initial' AS case_id_assigned,
  report_type, received_date, received_date_inferred, onset_date,
  reporter_type, reporter_country,
  patient_initials, patient_age, patient_sex,
  product AS suspect_drug, generic AS drug_generic, therapeutic_area, dose_text,
  event_verbatim, event_pt,
  seriousness_criteria, size(seriousness_criteria) > 0 AS is_serious,
  outcome,
  raw_text
FROM typed
""")

print(f"silver_extracted: {spark.table(f'{FQ}.silver_extracted').count()} documents")

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT file_name, case_id, report_type, received_date, onset_date, patient_initials, patient_age, patient_sex,
# MAGIC        reporter_type, suspect_drug, dose_text, event_pt, seriousness_criteria, outcome
# MAGIC FROM silver_extracted
# MAGIC ORDER BY file_name

# COMMAND ----------

# Self-check: headline values from backend/tests/test_extraction.py (the app's rule extractor).
# Shows mismatches instead of failing, so "Run all" never stops here.
EXPECTED = [  # file, case_ref, report_type, suspect_drug, event_pt, criteria (sorted, comma-joined), outcome
    ("01_email_initial_cardiolix.eml", "AE-2026-0142", "initial", "Cardiolix", "Gastrointestinal haemorrhage", "Hospitalization", "Recovering"),
    ("02_call_center_initial_oncovira.txt", "AE-2026-0143", "initial", "Oncovira", "Diarrhoea", "", "Not recovered"),
    ("03_pdf_form_hemavance.txt", "AE-2026-0144", "initial", "Hemavance", "Neutropenia", "Medically important", "Recovered"),
    ("04_portal_message_neurexa.txt", None, "initial", "Neurexa", "Dizziness", "", "Not recovered"),
    ("05_call_center_resent_oncovira.txt", "AE-2026-0143", "initial", "Oncovira", "Diarrhoea", "", "Not recovered"),
    ("06_email_followup_cardiolix.eml", "AE-2026-0142", "follow_up", "Cardiolix", None, "Life-threatening", "Recovered"),
    ("07_call_center_followup_oncovira.txt", "AE-2026-0143", "follow_up", "Oncovira", "Colitis", "Hospitalization", "Recovering"),
    ("08_email_missing_product.eml", None, "initial", None, "Rash", "", "Recovering"),
    ("09_fax_followup_before_initial_immunora.txt", "AE-2026-0199", "follow_up", "Immunora", "Pneumonia", "Hospitalization,Life-threatening", "Not recovered"),
    ("10_email_initial_immunora.eml", "AE-2026-0199", "initial", "Immunora", "Pneumonia", "Hospitalization", "Not recovered"),
]
spark.createDataFrame(
    EXPECTED, "file_name STRING, case_ref STRING, report_type STRING, suspect_drug STRING, event_pt STRING, criteria STRING, outcome STRING"
).createOrReplaceTempView("expected_headlines")

check = spark.sql("""
  SELECT e.file_name,
         filter(array(
           CASE WHEN NOT (s.case_ref <=> e.case_ref) THEN concat('case_ref=', coalesce(s.case_ref, 'NULL')) END,
           CASE WHEN NOT (s.report_type <=> e.report_type) THEN concat('report_type=', s.report_type) END,
           CASE WHEN NOT (s.suspect_drug <=> e.suspect_drug) THEN concat('suspect_drug=', coalesce(s.suspect_drug, 'NULL')) END,
           CASE WHEN NOT (s.event_pt <=> e.event_pt) THEN concat('event_pt=', coalesce(s.event_pt, 'NULL')) END,
           CASE WHEN NOT (array_join(array_sort(s.seriousness_criteria), ',') <=> e.criteria)
                THEN concat('criteria=', array_join(array_sort(s.seriousness_criteria), ',')) END,
           CASE WHEN NOT (s.outcome <=> e.outcome) THEN concat('outcome=', coalesce(s.outcome, 'NULL')) END
         ), x -> x IS NOT NULL) AS mismatches
  FROM expected_headlines e
  JOIN silver_extracted s ON s.file_name = e.file_name
  ORDER BY e.file_name
""")
n_bad = check.filter("size(mismatches) > 0").count()
print("All landed samples match the expected headline values." if n_bad == 0
      else f"{n_bad} sample(s) differ from the expected headline values - see the table.")
display(check)

# COMMAND ----------

# MAGIC %md
# MAGIC ### Data-quality rules -> valid or quarantine
# MAGIC * **Initial reports** must meet the ICH E2D minimum criteria for a valid case: an identifiable **patient**
# MAGIC   (initials, age or sex), an identifiable **reporter**, a **suspect product** and an **adverse event**.
# MAGIC * **Follow-up reports** must reference a case that has a valid initial report. A follow-up that arrives first
# MAGIC   (sample 09) is **late-arriving data**: it is parked in quarantine, not dropped.
# MAGIC * Plausibility: onset date not after the received date; received date not in the future.
# MAGIC
# MAGIC Every failure carries human-readable reasons in `dq_reasons`. Nothing is silently dropped.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TABLE silver_validated AS
# MAGIC WITH checked AS (
# MAGIC   SELECT *,
# MAGIC          filter(array(
# MAGIC            CASE WHEN report_type = 'initial' AND patient_initials IS NULL AND patient_age IS NULL AND patient_sex IS NULL
# MAGIC                 THEN 'ICH E2D minimum criteria - no identifiable patient (initials, age or sex)' END,
# MAGIC            CASE WHEN report_type = 'initial' AND reporter_type IS NULL
# MAGIC                 THEN 'ICH E2D minimum criteria - no identifiable reporter' END,
# MAGIC            CASE WHEN report_type = 'initial' AND suspect_drug IS NULL
# MAGIC                 THEN 'ICH E2D minimum criteria - no suspect product found in the product master' END,
# MAGIC            CASE WHEN report_type = 'initial' AND event_pt IS NULL
# MAGIC                 THEN 'ICH E2D minimum criteria - no adverse event term recognised' END,
# MAGIC            CASE WHEN onset_date > received_date
# MAGIC                 THEN concat('Onset date ', cast(onset_date AS STRING), ' is after the received date ', cast(received_date AS STRING)) END,
# MAGIC            CASE WHEN received_date > current_date()
# MAGIC                 THEN concat('Received date ', cast(received_date AS STRING), ' is in the future') END
# MAGIC          ), r -> r IS NOT NULL) AS record_reasons
# MAGIC   FROM silver_extracted
# MAGIC ),
# MAGIC cases_with_valid_initial AS (
# MAGIC   SELECT DISTINCT case_id FROM checked
# MAGIC   WHERE report_type = 'initial' AND size(record_reasons) = 0
# MAGIC )
# MAGIC SELECT c.*,
# MAGIC        concat(c.record_reasons, filter(array(
# MAGIC          CASE WHEN c.report_type = 'follow_up' AND c.case_id IS NULL
# MAGIC               THEN 'Follow-up report without a case reference' END,
# MAGIC          CASE WHEN c.report_type = 'follow_up' AND c.case_id IS NOT NULL AND k.case_id IS NULL
# MAGIC               THEN concat('Late-arriving follow-up - case ', c.case_id,
# MAGIC                           ' has no valid initial report yet (parked; a replay from Bronze heals it)') END
# MAGIC        ), r -> r IS NOT NULL)) AS dq_reasons
# MAGIC FROM checked c
# MAGIC LEFT JOIN cases_with_valid_initial k ON k.case_id = c.case_id;
# MAGIC
# MAGIC CREATE OR REPLACE TABLE silver_ae_reports AS
# MAGIC SELECT sha256, file_name, source_channel, ingested_at, case_id, case_id_assigned, report_type,
# MAGIC        received_date, received_date_inferred, onset_date, reporter_type, reporter_country,
# MAGIC        patient_initials, patient_age, patient_sex, suspect_drug, drug_generic, therapeutic_area,
# MAGIC        dose_text, event_verbatim, event_pt, seriousness_criteria, is_serious, outcome
# MAGIC FROM silver_validated
# MAGIC WHERE size(dq_reasons) = 0;
# MAGIC
# MAGIC CREATE OR REPLACE TABLE silver_quarantine AS
# MAGIC SELECT sha256, file_name, case_id, report_type, dq_reasons, current_timestamp() AS quarantined_at, raw_text
# MAGIC FROM silver_validated
# MAGIC WHERE size(dq_reasons) > 0;
# MAGIC
# MAGIC -- Status of every distinct document
# MAGIC SELECT file_name, case_id, report_type,
# MAGIC        CASE WHEN size(dq_reasons) = 0 THEN 'VALID -> silver_ae_reports' ELSE 'QUARANTINED' END AS status,
# MAGIC        dq_reasons
# MAGIC FROM silver_validated
# MAGIC ORDER BY status DESC, file_name

# COMMAND ----------

# MAGIC %md
# MAGIC ### Replay from Bronze heals late-arriving data
# MAGIC * **After batch 1:** `08` is quarantined (no suspect product - it stays there until a human adds the product)
# MAGIC   and `09` is quarantined (follow-up for `AE-2026-0199`, whose initial report has not arrived).
# MAGIC * **After batch 2:** the initial report `10` has landed. Silver and Gold are **rebuilt from Bronze** on every run,
# MAGIC   so `09` is re-evaluated, now passes, and becomes version 2 of `AE-2026-0199`. Only `08` remains in quarantine.
# MAGIC
# MAGIC Because Bronze keeps every raw document, any downstream table can be replayed after a rule fix or late data.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT file_name, case_id, report_type, dq_reasons, quarantined_at
# MAGIC FROM silver_quarantine
# MAGIC ORDER BY file_name

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. GOLD - SCD Type 2 case history with window functions
# MAGIC
# MAGIC Each case is a stream of reports: one initial report, then follow-ups (CDC updates). Per case:
# MAGIC 1. **Order** the reports: initial first, then by received date.
# MAGIC 2. **Running state** with a window `ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW`:
# MAGIC    * identity attributes (product, event, patient initials, onset) = `first(col, true)` - set by the first report;
# MAGIC    * changeable attributes (outcome, dose, age, sex, reporter, country) = `last(col, true)` - latest non-null value
# MAGIC      wins, i.e. **forward fill** (a follow-up that says nothing about the dose keeps the old dose);
# MAGIC    * seriousness criteria **accumulate**: `array_distinct(flatten(collect_list(...)))` - a case never silently
# MAGIC      becomes less serious; `is_serious = size(criteria) > 0`.
# MAGIC 3. **Change detection**: `md5` fingerprint of the business attributes; a report that changes nothing
# MAGIC    (sample 05, the re-sent call log) does not create a version.
# MAGIC 4. **Versions and validity**: `version = row_number()`, `valid_from = received_date`,
# MAGIC    `valid_to = lead(valid_from)`, `is_current = valid_to IS NULL`.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TABLE gold_ae_case_history AS
# MAGIC WITH ordered AS (
# MAGIC   -- 1) initial report first, then by received date (ties: arrival order)
# MAGIC   SELECT *,
# MAGIC          row_number() OVER (
# MAGIC            PARTITION BY case_id
# MAGIC            ORDER BY CASE WHEN report_type = 'initial' THEN 0 ELSE 1 END, received_date, ingested_at, file_name
# MAGIC          ) AS report_seq
# MAGIC   FROM silver_ae_reports
# MAGIC ),
# MAGIC state AS (
# MAGIC   -- 2) case state after each report (running window over everything received so far)
# MAGIC   SELECT
# MAGIC     case_id, report_seq, report_type, file_name AS source_file, received_date,
# MAGIC     first(suspect_drug, true)     OVER w AS suspect_drug,
# MAGIC     first(drug_generic, true)     OVER w AS drug_generic,
# MAGIC     first(therapeutic_area, true) OVER w AS therapeutic_area,
# MAGIC     first(event_pt, true)         OVER w AS event_pt,
# MAGIC     first(event_verbatim, true)   OVER w AS event_verbatim,
# MAGIC     first(patient_initials, true) OVER w AS patient_initials,
# MAGIC     first(onset_date, true)       OVER w AS onset_date,
# MAGIC     last(patient_age, true)       OVER w AS patient_age,
# MAGIC     last(patient_sex, true)       OVER w AS patient_sex,
# MAGIC     last(dose_text, true)         OVER w AS dose_text,
# MAGIC     last(reporter_type, true)     OVER w AS reporter_type,
# MAGIC     last(reporter_country, true)  OVER w AS reporter_country,
# MAGIC     coalesce(last(outcome, true) OVER w, 'Unknown') AS outcome,
# MAGIC     array_sort(array_distinct(flatten(collect_list(seriousness_criteria) OVER w))) AS seriousness_criteria,
# MAGIC     min(received_date) OVER w AS first_received,
# MAGIC     max(received_date) OVER w AS last_received
# MAGIC   FROM ordered
# MAGIC   WINDOW w AS (PARTITION BY case_id ORDER BY report_seq ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
# MAGIC ),
# MAGIC hashed AS (
# MAGIC   -- 3) fingerprint of the business attributes (to_json keeps field names, so NULLs are unambiguous)
# MAGIC   SELECT *,
# MAGIC          size(seriousness_criteria) > 0 AS is_serious,
# MAGIC          md5(to_json(named_struct(
# MAGIC            'suspect_drug', suspect_drug, 'event_pt', event_pt, 'event_verbatim', event_verbatim,
# MAGIC            'patient_initials', patient_initials, 'onset_date', onset_date, 'patient_age', patient_age,
# MAGIC            'patient_sex', patient_sex, 'dose_text', dose_text, 'reporter_type', reporter_type,
# MAGIC            'reporter_country', reporter_country, 'outcome', outcome,
# MAGIC            'seriousness_criteria', seriousness_criteria))) AS row_hash
# MAGIC   FROM state
# MAGIC ),
# MAGIC changes AS (
# MAGIC   -- keep only reports that changed the case
# MAGIC   SELECT *
# MAGIC   FROM (SELECT *, lag(row_hash) OVER (PARTITION BY case_id ORDER BY report_seq) AS prev_hash FROM hashed)
# MAGIC   WHERE prev_hash IS NULL OR prev_hash <> row_hash
# MAGIC ),
# MAGIC versioned AS (
# MAGIC   -- 4) version numbers and validity windows [valid_from, valid_to)
# MAGIC   SELECT *,
# MAGIC          CAST(row_number() OVER v AS INT) AS version,
# MAGIC          received_date                    AS valid_from,
# MAGIC          lead(received_date) OVER v       AS valid_to,
# MAGIC          lag(named_struct(
# MAGIC            'suspect_drug', suspect_drug, 'event_pt', event_pt, 'patient_age', patient_age,
# MAGIC            'patient_sex', patient_sex, 'dose_text', dose_text, 'reporter_type', reporter_type,
# MAGIC            'reporter_country', reporter_country, 'outcome', outcome,
# MAGIC            'seriousness_criteria', seriousness_criteria)) OVER v AS prev
# MAGIC   FROM changes
# MAGIC   WINDOW v AS (PARTITION BY case_id ORDER BY report_seq)
# MAGIC )
# MAGIC SELECT
# MAGIC   case_id, version, report_type, source_file,
# MAGIC   valid_from, valid_to, valid_to IS NULL AS is_current,
# MAGIC   suspect_drug, drug_generic, therapeutic_area, event_pt, event_verbatim, onset_date,
# MAGIC   patient_initials, patient_age, patient_sex, dose_text, reporter_type, reporter_country,
# MAGIC   seriousness_criteria, is_serious, outcome, first_received, last_received, row_hash,
# MAGIC   CASE WHEN prev IS NULL THEN CAST(array() AS ARRAY<STRING>)
# MAGIC        ELSE filter(array(
# MAGIC          CASE WHEN NOT (outcome <=> prev.outcome) THEN 'outcome' END,
# MAGIC          CASE WHEN NOT (seriousness_criteria <=> prev.seriousness_criteria) THEN 'seriousness_criteria' END,
# MAGIC          CASE WHEN NOT (dose_text <=> prev.dose_text) THEN 'dose_text' END,
# MAGIC          CASE WHEN NOT (patient_age <=> prev.patient_age) THEN 'patient_age' END,
# MAGIC          CASE WHEN NOT (patient_sex <=> prev.patient_sex) THEN 'patient_sex' END,
# MAGIC          CASE WHEN NOT (reporter_type <=> prev.reporter_type) THEN 'reporter_type' END,
# MAGIC          CASE WHEN NOT (reporter_country <=> prev.reporter_country) THEN 'reporter_country' END,
# MAGIC          CASE WHEN NOT (suspect_drug <=> prev.suspect_drug) THEN 'suspect_drug' END,
# MAGIC          CASE WHEN NOT (event_pt <=> prev.event_pt) THEN 'event_pt' END
# MAGIC        ), f -> f IS NOT NULL)
# MAGIC   END AS changed_fields
# MAGIC FROM versioned;
# MAGIC
# MAGIC SELECT case_id, version, source_file, valid_from, valid_to, is_current,
# MAGIC        suspect_drug, event_pt, outcome, seriousness_criteria, is_serious, changed_fields
# MAGIC FROM gold_ae_case_history
# MAGIC ORDER BY case_id, version

# COMMAND ----------

# MAGIC %md
# MAGIC **What to point at** (after batch 2):
# MAGIC * `AE-2026-0142`: v1 (initial e-mail) outcome *Recovering*, criteria *Hospitalization* -> v2 (follow-up 06)
# MAGIC   outcome *Recovered*, criteria + *Life-threatening*. v1 is closed (`valid_to` = v2's `valid_from`), not overwritten.
# MAGIC * `AE-2026-0143`: v1 non-serious (`not hospitalised` was negated) -> v2 (follow-up 07) **serious**
# MAGIC   (Hospitalization). Sample 05 (re-sent call log, same facts) did **not** create a version.
# MAGIC * `AE-2026-0199`: v1 = initial report 10, v2 = the fax 09 that had arrived first - ordered by business time,
# MAGIC   not arrival time.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT case_id, version, source_file, valid_from, valid_to, is_current, outcome,
# MAGIC        seriousness_criteria, is_serious, dose_text, changed_fields
# MAGIC FROM gold_ae_case_history
# MAGIC WHERE case_id IN ('AE-2026-0142', 'AE-2026-0143', 'AE-2026-0199')
# MAGIC ORDER BY case_id, version

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. GOLD current state - idempotent Delta MERGE
# MAGIC `gold_ae_case` is the SCD Type 1 table applications query (one row per case). It is created **once** with
# MAGIC **Change Data Feed** enabled, then maintained with `MERGE`:
# MAGIC * new case -> `INSERT`; changed case (fingerprint differs) -> `UPDATE`; unchanged case -> **untouched**.
# MAGIC * Delta `MERGE` is ACID: readers see the table before or after the merge, never half of it.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE TABLE IF NOT EXISTS gold_ae_case (
# MAGIC   case_id              STRING NOT NULL,
# MAGIC   version              INT,
# MAGIC   suspect_drug         STRING,
# MAGIC   drug_generic         STRING,
# MAGIC   therapeutic_area     STRING,
# MAGIC   event_pt             STRING,
# MAGIC   event_verbatim       STRING,
# MAGIC   onset_date           DATE,
# MAGIC   patient_initials     STRING,
# MAGIC   patient_age          INT,
# MAGIC   patient_sex          STRING,
# MAGIC   dose_text            STRING,
# MAGIC   reporter_type        STRING,
# MAGIC   reporter_country     STRING,
# MAGIC   seriousness_criteria ARRAY<STRING>,
# MAGIC   is_serious           BOOLEAN,
# MAGIC   outcome              STRING,
# MAGIC   first_received       DATE,
# MAGIC   last_received        DATE,
# MAGIC   row_hash             STRING,
# MAGIC   last_updated         TIMESTAMP
# MAGIC )
# MAGIC USING DELTA
# MAGIC COMMENT 'Current state of each adverse-event case (SCD Type 1), maintained by MERGE'
# MAGIC TBLPROPERTIES (delta.enableChangeDataFeed = true)

# COMMAND ----------

MERGE_SQL = """
MERGE INTO gold_ae_case AS t
USING (
  SELECT case_id, version, suspect_drug, drug_generic, therapeutic_area, event_pt, event_verbatim,
         onset_date, patient_initials, patient_age, patient_sex, dose_text, reporter_type,
         reporter_country, seriousness_criteria, is_serious, outcome, first_received, last_received,
         row_hash, current_timestamp() AS last_updated
  FROM gold_ae_case_history
  WHERE is_current
) AS s
ON t.case_id = s.case_id
WHEN MATCHED AND t.row_hash <> s.row_hash THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
"""
display(spark.sql(MERGE_SQL))   # rows inserted / updated by this run

# COMMAND ----------

# MAGIC %md
# MAGIC ### Idempotency: run the exact same MERGE again
# MAGIC Nothing changed in the source, every `row_hash` matches, so the second run affects **0 rows**. Re-running the
# MAGIC whole notebook (or a Job retry after a failure) is therefore safe.

# COMMAND ----------

display(spark.sql(MERGE_SQL))   # expect num_affected_rows = 0

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT case_id, version, suspect_drug, event_pt, is_serious, seriousness_criteria, outcome,
# MAGIC        first_received, last_received, last_updated
# MAGIC FROM gold_ae_case
# MAGIC ORDER BY case_id

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. Change Data Feed and time travel
# MAGIC * **`DESCRIBE HISTORY`** - every commit to the table (who, when, which operation, how many rows).
# MAGIC * **Change Data Feed** (`table_changes`) - row-level changes: `insert`, `update_preimage` / `update_postimage`,
# MAGIC   `delete`, with the commit version. Downstream consumers (e.g. a safety database or the app) read only what
# MAGIC   changed instead of re-reading the table. The read starts at the earliest version in the history, so it also works
# MAGIC   on the very first run.
# MAGIC * **Time travel** - `VERSION AS OF n` reads the table as it was (audit, debugging, reproducing a report).
# MAGIC   With the demo flow, the first MERGE is the state after batch 1.

# COMMAND ----------

gold_case = f"{FQ}.gold_ae_case"
history = spark.sql(f"DESCRIBE HISTORY {gold_case}")
display(history.select("version", "timestamp", "operation", "operationMetrics").orderBy("version"))

first_version = history.agg(F.min("version")).collect()[0][0]
try:
    changes = spark.sql(f"""
        SELECT _commit_version, _commit_timestamp, _change_type, case_id, version,
               outcome, is_serious, seriousness_criteria
        FROM table_changes('{gold_case}', {first_version})
        ORDER BY _commit_version, case_id,
                 CASE _change_type WHEN 'update_preimage' THEN 0 WHEN 'update_postimage' THEN 1 ELSE 2 END
    """)
    display(changes)
except Exception as e:  # e.g. the table was created without CDF by an older version of this notebook
    print(f"Change Data Feed not readable from version {first_version}: {e}")

# COMMAND ----------

merge_versions = sorted(r["version"] for r in history.filter("operation = 'MERGE'").select("version").collect())
if merge_versions:
    v = merge_versions[0]
    print(f"Time travel: gold_ae_case AS OF version {v} (first MERGE) vs. now")
    display(spark.sql(f"""
        SELECT 'now' AS as_of, case_id, version, outcome, is_serious,
               array_join(seriousness_criteria, ', ') AS criteria
        FROM {gold_case}
        UNION ALL
        SELECT 'version {v}' AS as_of, case_id, version, outcome, is_serious,
               array_join(seriousness_criteria, ', ') AS criteria
        FROM {gold_case} VERSION AS OF {v}
        ORDER BY case_id, as_of
    """))
else:
    print("No MERGE in the history yet.")

# Undo a bad load in one statement (not executed):  RESTORE TABLE gold_ae_case TO VERSION AS OF <n>

# COMMAND ----------

# MAGIC %md
# MAGIC ## 8. Gold aggregates
# MAGIC * `gold_cases_by_product` - case counts per product (dashboard / signal-detection input).
# MAGIC * `gold_regulatory_clock` - serious cases must reach regulators within **15 calendar days**. Day 0 is the day the
# MAGIC   company first knew the case was serious. The SCD2 history tells us when that was: for `AE-2026-0143` the clock
# MAGIC   starts with the follow-up on 18 Nov, not with the initial non-serious report on 30 Oct.
# MAGIC   (For initially serious cases `serious_since = first_received`, which is the rule the app's view uses.)

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TABLE gold_cases_by_product AS
# MAGIC SELECT p.product, p.generic, p.therapeutic_area,
# MAGIC        count(c.case_id)                       AS cases,
# MAGIC        count_if(c.is_serious)                 AS serious_cases,
# MAGIC        count_if(c.outcome = 'Not recovered')  AS not_recovered_cases
# MAGIC FROM ref_products p
# MAGIC LEFT JOIN gold_ae_case c ON c.suspect_drug = p.product
# MAGIC GROUP BY p.product, p.generic, p.therapeutic_area;
# MAGIC
# MAGIC SELECT * FROM gold_cases_by_product ORDER BY cases DESC, product

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE VIEW gold_regulatory_clock AS
# MAGIC WITH serious_since AS (
# MAGIC   SELECT case_id, min(valid_from) AS serious_since
# MAGIC   FROM gold_ae_case_history
# MAGIC   WHERE is_serious
# MAGIC   GROUP BY case_id
# MAGIC )
# MAGIC SELECT c.case_id, c.suspect_drug, c.event_pt, c.is_serious, c.seriousness_criteria,
# MAGIC        c.first_received, s.serious_since,
# MAGIC        CASE WHEN c.is_serious THEN date_add(s.serious_since, 15) END                  AS expedited_due_date,
# MAGIC        CASE WHEN c.is_serious THEN 'Expedited (15-day)' ELSE 'Periodic report' END AS reporting_route
# MAGIC FROM gold_ae_case c
# MAGIC LEFT JOIN serious_since s ON s.case_id = c.case_id;
# MAGIC
# MAGIC SELECT * FROM gold_regulatory_clock ORDER BY is_serious DESC, expedited_due_date, case_id

# COMMAND ----------

# MAGIC %md
# MAGIC ## 9. Optional - production pattern (commented out, Run all never executes it)
# MAGIC * **Serve Gold to the app's PostgreSQL** with the Spark JDBC writer, credentials from a **secret scope**
# MAGIC   (never in code). Writes to a separate table so the app's own tables are untouched.
# MAGIC * **Pull the app's CDC feed** `GET /api/changes?since=<watermark>` (query-based CDC on `valid_from`) and keep the
# MAGIC   watermark between runs.
# MAGIC
# MAGIC Both need network access from serverless compute to the database / API, which Free Edition may not allow.

# COMMAND ----------

# ---------------- PRODUCTION PATTERN - not executed ----------------
# (1) Gold -> PostgreSQL over JDBC (secrets from a Databricks secret scope)
#
# jdbc_url = dbutils.secrets.get(scope="ae-lakehouse", key="pg-jdbc-url")   # jdbc:postgresql://host:5432/ae
# (spark.table(f"{FQ}.gold_ae_case")
#     .withColumn("seriousness_criteria", F.array_join("seriousness_criteria", ","))   # portable type
#     .write.format("jdbc")
#     .option("url", jdbc_url)
#     .option("dbtable", "gold.ae_case_from_lakehouse")
#     .option("user", dbutils.secrets.get(scope="ae-lakehouse", key="pg-user"))
#     .option("password", dbutils.secrets.get(scope="ae-lakehouse", key="pg-password"))
#     .option("driver", "org.postgresql.Driver")
#     .mode("overwrite")
#     .save())
#
# (2) Poll the app's CDC endpoint with a watermark
#
# import requests
# api = dbutils.secrets.get(scope="ae-lakehouse", key="app-base-url")
# watermark = None                                    # in production: read from a small Delta control table
# resp = requests.get(f"{api}/api/changes", params={"since": watermark} if watermark else {}, timeout=30)
# resp.raise_for_status()
# feed = resp.json()                                  # {"watermark": ..., "count": n, "changes": [...]}
# if feed["count"]:
#     spark.createDataFrame(feed["changes"]).write.mode("append").saveAsTable(f"{FQ}.bronze_app_changes")
# watermark = feed["watermark"]                       # persist for the next run

# COMMAND ----------

# MAGIC %md
# MAGIC ## 10. How this maps to production
# MAGIC * **Lakeflow Declarative Pipelines** (formerly Delta Live Tables) - `02_lakeflow_declarative_pipeline.sql` is the
# MAGIC   declarative version of this notebook: streaming tables, **expectations** instead of hand-written DQ arrays, and
# MAGIC   `APPLY CHANGES` / `AUTO CDC ... STORED AS SCD TYPE 2` instead of the window-function SCD2. The platform then
# MAGIC   handles checkpoints, retries, lineage and data-quality metrics.
# MAGIC * **Unity Catalog governance** - automatic table/column **lineage** (Bronze -> Gold), grants per layer
# MAGIC   (analysts read Gold only), and **column masks / row filters** for patient data (initials, age) so PHI is masked
# MAGIC   for everyone outside the safety team. Tags such as `pii` on sensitive columns.
# MAGIC * **Lakeflow Jobs** - schedule the pipeline (or trigger on file arrival in the landing volume), retries, alerts on
# MAGIC   failure; widgets become job parameters.
# MAGIC * **Performance** - `OPTIMIZE` / **liquid clustering** (`CLUSTER BY (case_id)`) on Gold, predictive optimization,
# MAGIC   incremental Silver (streaming) instead of the full rebuild used here for an explicit replay.
# MAGIC * **Monitoring** - quarantine size and age, expectation pass rates, regulatory-clock breaches (SQL alerts),
# MAGIC   Lakehouse Monitoring on Gold tables, the pipeline event log.
# MAGIC * **Extraction** - the regex rules are the deterministic baseline; an LLM extractor (`ai_query` in SQL, as the app
# MAGIC   does with its LLM path) can fill fields the rules miss, with the rules as validation and fallback.
