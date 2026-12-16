"""Read-only SQL console over the lakehouse tables.

Safety layers: a separate non-superuser login (`analyst`) that only has SELECT,
read-only transactions, a 3-second statement timeout, single statements only,
and a row cap.
"""
from __future__ import annotations

import time
from datetime import date, datetime
from decimal import Decimal

import psycopg

from .config import settings

MAX_ROWS = 200

EXAMPLES = [
    {
        "title": "Gold: cases and seriousness by product",
        "query": """SELECT product, therapeutic_area, cases, serious,
       ROUND(100.0 * serious / NULLIF(cases, 0), 1) AS pct_serious
FROM gold.v_cases_by_product
ORDER BY cases DESC;""",
    },
    {
        "title": "SCD Type 2: full version history",
        "query": """SELECT case_id, version, outcome, is_serious, seriousness_criteria,
       changed_fields, valid_from, valid_to, is_current
FROM gold.ae_case_history
ORDER BY case_id, version;""",
    },
    {
        "title": "Point-in-time: what did we know 5 minutes ago?",
        "query": """SELECT case_id, version, outcome, is_serious
FROM gold.ae_case_history
WHERE valid_from <= now() - interval '5 minutes'
  AND (valid_to IS NULL OR valid_to > now() - interval '5 minutes')
ORDER BY case_id;""",
    },
    {
        "title": "Regulatory clock: 15-day expedited reporting",
        "query": """SELECT case_id, suspect_drug, event_pt, first_received,
       serious_since, expedited_due_date, reporting_route,
       expedited_due_date - CURRENT_DATE AS days_left
FROM gold.v_regulatory_clock
ORDER BY expedited_due_date NULLS LAST;""",
    },
    {
        "title": "Window function: report lag per product",
        "query": """SELECT case_id, suspect_drug, onset_date, first_received,
       first_received - onset_date AS days_onset_to_report,
       RANK() OVER (PARTITION BY suspect_drug
                    ORDER BY first_received - onset_date DESC) AS lag_rank_in_product
FROM gold.ae_case
WHERE onset_date IS NOT NULL
ORDER BY suspect_drug, lag_rank_in_product;""",
    },
    {
        "title": "Data quality: quarantine reasons",
        "query": """SELECT reason, COUNT(*) AS documents
FROM silver.quarantine, UNNEST(reasons) AS reason
GROUP BY reason
ORDER BY documents DESC;""",
    },
    {
        "title": "Medallion row counts per layer",
        "query": """SELECT 'bronze.raw_documents' AS table_name, COUNT(*) AS rows FROM bronze.raw_documents
UNION ALL SELECT 'silver.ae_reports', COUNT(*) FROM silver.ae_reports
UNION ALL SELECT 'silver.quarantine', COUNT(*) FROM silver.quarantine
UNION ALL SELECT 'gold.ae_case', COUNT(*) FROM gold.ae_case
UNION ALL SELECT 'gold.ae_case_history', COUNT(*) FROM gold.ae_case_history;""",
    },
    {
        "title": "Audit trail: latest pipeline events",
        "query": """SELECT event_id, doc_id, stage, status, message, duration_ms, created_at
FROM ops.pipeline_events
ORDER BY event_id DESC
LIMIT 50;""",
    },
]


class QueryError(ValueError):
    pass


def run_query(query: str) -> dict:
    q = query.strip().rstrip(";").strip()
    if not q:
        raise QueryError("Query is empty")
    if ";" in q:
        raise QueryError("Only a single statement is allowed")
    if q.split(None, 1)[0].lower() not in ("select", "with", "explain", "table", "values"):
        raise QueryError("Only read queries (SELECT / WITH / EXPLAIN) are allowed")

    t0 = time.perf_counter()
    try:
        with psycopg.connect(settings.analyst_database_url, connect_timeout=5,
                             options="-c statement_timeout=3000 -c default_transaction_read_only=on") as conn:
            with conn.transaction():
                cur = conn.execute(q)
                if cur.description is None:
                    raise QueryError("Query returned no result set")
                columns = [c.name for c in cur.description]
                rows = cur.fetchmany(MAX_ROWS + 1)
    except psycopg.Error as exc:
        raise QueryError(str(exc).strip()) from exc
    truncated = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]
    return {
        "columns": columns,
        "rows": [[_jsonable(v) for v in row] for row in rows],
        "row_count": len(rows),
        "truncated": truncated,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def _jsonable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (bytes, memoryview)):
        return f"<{len(bytes(v))} bytes>"
    if isinstance(v, list):
        return [_jsonable(x) for x in v]
    if isinstance(v, (str, int, float, bool, dict)) or v is None:
        return v
    return str(v)
