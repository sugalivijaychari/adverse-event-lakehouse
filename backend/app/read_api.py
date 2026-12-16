"""Read-side queries used by the UI (all plain SQL, no ORM)."""
from __future__ import annotations

from datetime import datetime

from .db import pool

_LAYER_STATUS = """
    CASE WHEN q.doc_id IS NOT NULL THEN 'quarantined'
         WHEN EXISTS (SELECT 1 FROM gold.ae_case_history h WHERE h.source_doc_id = d.doc_id) THEN 'gold'
         WHEN s.doc_id IS NOT NULL THEN 'silver'
         ELSE 'bronze' END
"""


def list_documents() -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(
            f"""
            SELECT d.doc_id, d.file_name, d.source_channel, d.sha256, d.size_bytes, d.ingested_at,
                   {_LAYER_STATUS} AS layer_status,
                   COALESCE(s.case_id, q.extracted ->> 'case_id') AS case_id
            FROM bronze.raw_documents d
            LEFT JOIN silver.ae_reports s USING (doc_id)
            LEFT JOIN silver.quarantine q USING (doc_id)
            ORDER BY d.doc_id DESC
            """
        ).fetchall()


def get_document(doc_id: int) -> dict | None:
    with pool.connection() as conn:
        doc = conn.execute(
            """
            SELECT doc_id, file_name, content_type, source_channel, sha256, size_bytes,
                   ingested_at, raw_text
            FROM bronze.raw_documents WHERE doc_id = %s
            """,
            (doc_id,),
        ).fetchone()
        if doc is None:
            return None
        doc["silver"] = conn.execute(
            "SELECT * FROM silver.ae_reports WHERE doc_id = %s", (doc_id,)
        ).fetchone()
        doc["quarantine"] = conn.execute(
            "SELECT reasons, extracted, quarantined_at FROM silver.quarantine WHERE doc_id = %s",
            (doc_id,),
        ).fetchone()
        doc["events"] = conn.execute(
            "SELECT stage, status, message, duration_ms, created_at FROM ops.pipeline_events "
            "WHERE doc_id = %s ORDER BY event_id",
            (doc_id,),
        ).fetchall()
        return doc


def list_cases() -> list[dict]:
    with pool.connection() as conn:
        return conn.execute("SELECT * FROM gold.v_case_summary ORDER BY last_updated DESC").fetchall()


def get_case(case_id: str) -> dict | None:
    with pool.connection() as conn:
        current = conn.execute(
            "SELECT * FROM gold.v_case_summary WHERE case_id = %s", (case_id,)
        ).fetchone()
        if current is None:
            return None
        history = conn.execute(
            "SELECT h.*, p.therapeutic_area FROM gold.ae_case_history h "
            "LEFT JOIN gold.dim_product p USING (product_key) "
            "WHERE h.case_id = %s ORDER BY h.version",
            (case_id,),
        ).fetchall()
        return {"current": current, "history": history}


def list_quarantine() -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(
            """
            SELECT q.doc_id, d.file_name, q.reasons, q.extracted, q.quarantined_at
            FROM silver.quarantine q JOIN bronze.raw_documents d USING (doc_id)
            ORDER BY q.quarantined_at DESC
            """
        ).fetchall()


def metrics() -> dict:
    with pool.connection() as conn:
        kpis = conn.execute(
            """
            SELECT
              (SELECT COUNT(*) FROM bronze.raw_documents)                                   AS documents,
              (SELECT COUNT(*) FROM ops.pipeline_events
                WHERE stage = 'bronze' AND status = 'duplicate')                             AS duplicates_blocked,
              (SELECT COUNT(*) FROM gold.ae_case)                                           AS cases,
              (SELECT COUNT(*) FROM gold.ae_case WHERE is_serious)                          AS serious_cases,
              (SELECT COUNT(*) FROM silver.quarantine)                                      AS quarantined,
              (SELECT COUNT(*) FROM gold.ae_case_history)                                   AS case_versions,
              (SELECT COUNT(*) FROM silver.ae_reports WHERE extraction_method = 'llm')      AS llm_extractions,
              (SELECT COUNT(*) FROM silver.ae_reports WHERE extraction_method = 'rules')    AS rules_extractions
            """
        ).fetchone()
        layer_counts = conn.execute(
            """
            SELECT (SELECT COUNT(*) FROM bronze.raw_documents)  AS bronze,
                   (SELECT COUNT(*) FROM silver.ae_reports)     AS silver,
                   (SELECT COUNT(*) FROM silver.quarantine)     AS quarantine,
                   (SELECT COUNT(*) FROM gold.ae_case)          AS gold_cases,
                   (SELECT COUNT(*) FROM gold.ae_case_history)  AS gold_versions
            """
        ).fetchone()
        return {
            "kpis": kpis,
            "by_product": conn.execute(
                "SELECT * FROM gold.v_cases_by_product ORDER BY cases DESC, product"
            ).fetchall(),
            "by_month": conn.execute("SELECT * FROM gold.v_cases_by_month ORDER BY month").fetchall(),
            "by_outcome": conn.execute(
                "SELECT outcome, COUNT(*) AS cases FROM gold.ae_case GROUP BY outcome ORDER BY cases DESC"
            ).fetchall(),
            "layer_counts": layer_counts,
            # Serious cases and their 15-day expedited due date, most urgent first.
            "regulatory_clock": conn.execute(
                """
                SELECT case_id, suspect_drug, event_pt, serious_since, expedited_due_date,
                       expedited_due_date - CURRENT_DATE AS days_left
                FROM gold.v_regulatory_clock
                WHERE is_serious
                ORDER BY expedited_due_date, case_id
                LIMIT 8
                """
            ).fetchall(),
            # The audit trail's newest entries, for the "latest activity" panel.
            "latest_events": conn.execute(
                """
                SELECT e.event_id, e.doc_id, d.file_name, e.stage, e.status, e.message, e.created_at
                FROM ops.pipeline_events e
                LEFT JOIN bronze.raw_documents d ON d.doc_id = e.doc_id
                ORDER BY e.event_id DESC
                LIMIT 8
                """
            ).fetchall(),
        }


def changes_since(since: datetime | None) -> dict:
    """Query-based CDC feed: every Gold version created after the watermark."""
    with pool.connection() as conn:
        rows = conn.execute(
            """
            SELECT case_id, version,
                   CASE WHEN version = 1 THEN 'insert' ELSE 'update' END AS change_type,
                   changed_fields, valid_from, suspect_drug, event_pt, is_serious,
                   seriousness_criteria, outcome, source_doc_id
            FROM gold.ae_case_history
            WHERE %(since)s::timestamptz IS NULL OR valid_from > %(since)s::timestamptz
            ORDER BY valid_from, case_id
            LIMIT 1000
            """,
            {"since": since},
        ).fetchall()
    watermark = rows[-1]["valid_from"] if rows else since
    return {"watermark": watermark, "count": len(rows), "changes": rows}
