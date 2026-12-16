# Databricks: the same pipeline at lakehouse scale

These files run the app's medallion pipeline (Bronze -> Silver -> Gold, with follow-up reports applied as CDC updates) on Databricks with Delta Lake. They target **Databricks Free Edition**, which provides serverless compute and Unity Catalog with the default catalog `workspace`. All data is synthetic and every product name is fictional.

| File | What it is |
|---|---|
| `01_medallion_ae_pipeline.py` | The notebook to run. It shows Auto Loader incremental ingestion into Bronze, dedup by content hash, Spark SQL extraction into Silver, ICH E2D data-quality rules with a quarantine table, an SCD Type 2 case history built with window functions, an idempotent Delta `MERGE`, Change Data Feed and time travel. |
| `02_lakeflow_declarative_pipeline.sql` | The same pipeline as Lakeflow Declarative Pipelines (formerly Delta Live Tables), tested on Free Edition serverless. It has streaming tables, expectations with a quarantine table, and `APPLY CHANGES` / `AUTO CDC ... STORED AS SCD TYPE 2`. Setup steps are in the file header. |

## Run it on Databricks Free Edition

1. Get the notebook into your workspace with one of these:
   - **Git folder:** Workspace -> Create -> Git folder, paste `https://github.com/sugalivijaychari/adverse-event-lakehouse`, then open `databricks/01_medallion_ae_pipeline`.
   - **Import:** Workspace -> Import, then upload `01_medallion_ae_pipeline.py`. It is in Databricks notebook source format, so it opens as a notebook.
2. Attach **Serverless** compute and click **Run all**.

The notebook creates the schema `workspace.ae_lakehouse`, the volumes `landing` (raw files) and `checkpoints`, and its own tables. You can change the catalog and schema with the widgets. Every cell can be run again safely: objects are created with `IF NOT EXISTS` or `CREATE OR REPLACE`, files already landed are skipped, Auto Loader only picks up new files, and the MERGE is idempotent.

`reset = true` drops only the notebook's own tables and views, and clears its landing and checkpoint folders. It never drops the schema, so other tables in it (for example the app's `app_*` tables) are left alone. Set it back to `false` after the reset run.

If the serverless session restarts in the middle of the demo, run the Setup cell again (or use Run all). It sets `USE CATALOG` / `USE SCHEMA`, which the SQL cells rely on.

## Suggested demo flow

1. Set the widgets to `reset = true` and `batch = 1`, then Run all. Set `reset` back to `false`.
   - **Bronze:** 7 files ingested by Auto Loader, each with a sha256.
   - **Silver:** the self-check cell confirms the extracted values match the app's unit tests. Quarantine holds **08** (no suspect product) and **09** (a follow-up for `AE-2026-0199` that arrived before its initial report).
   - **Gold:** 4 cases, all at version 1. The re-sent call log 05 did not create a version. The MERGE inserts 4 rows.
   - Show that **MERGE is idempotent**: the second run of the same statement affects 0 rows.
2. Set `batch = 2`, then Run all. This lands 06, 07, 10, plus an exact duplicate of 01.
   - **Bronze:** Auto Loader ingests only the 4 new files. `bronze_dedup` shows that the redelivered copy of 01 has the same sha256.
   - **Replay from Bronze heals 09:** its initial report (10) is now present, so 09 is valid. Only 08 stays in quarantine.
   - **SCD2 history:**
     - `AE-2026-0142` goes from v1 to v2: outcome Recovering becomes Recovered, and Life-threatening is added.
     - `AE-2026-0143` becomes serious in v2.
     - `AE-2026-0199` has v1 from report 10 and v2 from report 09, in business order rather than arrival order.
   - **MERGE:** 2 updates and 1 insert. A second run changes nothing.
   - **Change Data Feed:** shows `update_preimage` / `update_postimage` for the two updated cases.
   - **Time travel:** shows the batch 1 state next to the current state. `DESCRIBE HISTORY` lists every commit.
   - **Regulatory clock:** the 15-day due date starts on the day each case became serious.
3. Walk through `02_lakeflow_declarative_pipeline.sql` to show how the declarative version replaces the hand-written steps.

`batch = all` lands everything in one run. That is fine for a quick check, but the time-travel comparison then has only one load to show.

## Tested on Databricks Free Edition (2026-12-16)

| Run | Result |
|---|---|
| Notebook 01, `reset=true`, `batch=1` (serverless job, 156 s) | Bronze 7 · Silver 5 · quarantine 2 (08, 09) · Gold 4 cases · MERGE inserted 4, re-run 0 |
| Notebook 01, `batch=2` (111 s) | Bronze 11 · quarantine 1 (09 healed) · Gold 5 cases, 8 versions · MERGE inserted 1, updated 2, re-run 0 · CDF shows pre/post images |
| Pipeline 02 (serverless, 85 s) | Bronze 11 · Silver 10 · quarantine 1 · Gold 5 cases - same Gold state as notebook 01 and the app |
