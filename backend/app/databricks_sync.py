"""Push Gold changes from PostgreSQL into a Databricks Delta table (watermark CDC).

Uses the Databricks SQL Statement Execution API over HTTPS — no JDBC driver, no cluster,
just a serverless SQL warehouse:

1. read the last watermark from ops.sync_state;
2. select every Gold version created *or closed* since then (minus a small overlap
   window, so a transaction that committed late is never missed);
3. send the rows as ONE JSON string parameter (no SQL string-building, no injection)
   and MERGE them into a Delta table keyed by (case_id, version);
4. advance the watermark only after Databricks reports SUCCEEDED.

Re-sending rows is harmless: MERGE on the natural key makes the sync idempotent.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone

from .config import settings
from .db import pool

COLUMNS = [
    ("case_id", "STRING"), ("version", "INT"), ("suspect_drug", "STRING"),
    ("drug_generic", "STRING"), ("therapeutic_area", "STRING"), ("dose_text", "STRING"),
    ("event_verbatim", "STRING"), ("event_pt", "STRING"), ("onset_date", "DATE"),
    ("is_serious", "BOOLEAN"), ("seriousness_criteria", "ARRAY<STRING>"), ("outcome", "STRING"),
    ("patient_initials", "STRING"), ("patient_age", "INT"), ("patient_sex", "STRING"),
    ("reporter_type", "STRING"), ("reporter_country", "STRING"), ("first_received", "DATE"),
    ("last_received", "DATE"), ("changed_fields", "ARRAY<STRING>"), ("source_doc_id", "BIGINT"),
    ("valid_from", "TIMESTAMP"), ("valid_to", "TIMESTAMP"), ("is_current", "BOOLEAN"),
]
OVERLAP_SECONDS = 10
COOLDOWN_SECONDS = 10
_lock = threading.Lock()
_last_run = 0.0
_ddl_done = False


class DatabricksError(RuntimeError):
    pass


def configured() -> bool:
    return bool(settings.databricks_host and settings.databricks_token and settings.databricks_warehouse_id)


def target_table() -> str:
    return f"{settings.databricks_schema}.app_gold_case_history"


# ------------------------------------------------------------ SQL text ----
def _json_type(t: str) -> str:
    return "STRING" if t in ("DATE", "TIMESTAMP") else t  # dates travel as ISO strings


_JSON_SCHEMA = "ARRAY<STRUCT<" + ", ".join(f"{c}: {_json_type(t)}" for c, t in COLUMNS) + ">>"
_SELECT = ", ".join(
    f"to_date({c}) AS {c}" if t == "DATE" else f"to_timestamp({c}) AS {c}" if t == "TIMESTAMP" else c
    for c, t in COLUMNS
)
_SOURCE = (f"SELECT {_SELECT}, current_timestamp() AS synced_at "
           f"FROM (SELECT inline(from_json(:payload, '{_JSON_SCHEMA}'))) AS src")


def _ddl() -> list[str]:
    cols = ", ".join(f"{c} {t}" for c, t in COLUMNS)
    return [
        f"CREATE SCHEMA IF NOT EXISTS {settings.databricks_schema}",
        f"CREATE TABLE IF NOT EXISTS {target_table()} ({cols}, synced_at TIMESTAMP) "
        "COMMENT 'Gold case versions pushed from the PostgreSQL app (watermark CDC)' "
        "TBLPROPERTIES (delta.enableChangeDataFeed = true)",
        f"CREATE OR REPLACE VIEW {settings.databricks_schema}.app_gold_case_current AS "
        f"SELECT * FROM {target_table()} WHERE is_current",
    ]


def _merge_sql(full_refresh: bool) -> str:
    sql = (f"MERGE INTO {target_table()} AS t USING ({_SOURCE}) AS s "
           "ON t.case_id = s.case_id AND t.version = s.version "
           # SCD2 versions are immutable except when closed (valid_to / is_current) or
           # re-created by a replay (valid_from) - only then is the row rewritten.
           "WHEN MATCHED AND (t.valid_to IS DISTINCT FROM s.valid_to "
           "OR t.is_current IS DISTINCT FROM s.is_current "
           "OR t.valid_from IS DISTINCT FROM s.valid_from) THEN UPDATE SET * "
           "WHEN NOT MATCHED THEN INSERT *")
    if full_refresh:  # rows that no longer exist in the app are removed too
        sql += " WHEN NOT MATCHED BY SOURCE THEN DELETE"
    return sql


# ---------------------------------------------------------- HTTP client ----
def _request(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        settings.databricks_host.rstrip("/") + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {settings.databricks_token}",
                 "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        raise DatabricksError(f"HTTP {exc.code}: {exc.read().decode(errors='replace')[:300]}") from exc
    except urllib.error.URLError as exc:
        raise DatabricksError(f"Cannot reach Databricks: {exc.reason}") from exc


def execute(statement: str, parameters: list[dict] | None = None, timeout_s: int = 240) -> dict:
    """Run one statement on the SQL warehouse and wait for it (warehouse may need to start)."""
    body = {"warehouse_id": settings.databricks_warehouse_id, "statement": statement,
            "wait_timeout": "30s", "on_wait_timeout": "CONTINUE"}
    if parameters:
        body["parameters"] = parameters
    resp = _request("POST", "/api/2.0/sql/statements", body)
    deadline = time.monotonic() + timeout_s
    while resp["status"]["state"] in ("PENDING", "RUNNING"):
        if time.monotonic() > deadline:
            raise DatabricksError("Timed out waiting for the SQL warehouse")
        time.sleep(2)
        resp = _request("GET", f"/api/2.0/sql/statements/{resp['statement_id']}")
    if resp["status"]["state"] != "SUCCEEDED":
        err = resp["status"].get("error", {})
        raise DatabricksError(err.get("message") or resp["status"]["state"])
    return resp


def _merge_metrics(resp: dict) -> dict:
    """MERGE returns one row: num_affected_rows, num_updated_rows, num_deleted_rows, num_inserted_rows."""
    try:
        cols = [c["name"] for c in resp["manifest"]["schema"]["columns"]]
        return {c: int(v) for c, v in zip(cols, resp["result"]["data_array"][0])}
    except (KeyError, IndexError, TypeError, ValueError):
        return {}


# ----------------------------------------------------------------- sync ----
def _jsonable(v):
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")
    if isinstance(v, date):
        return v.isoformat()
    return v


def _record(status: str, message: str, rows: int, watermark, elapsed_ms: int) -> None:
    with pool.connection() as conn:
        with conn.transaction():
            conn.execute(
                """
                INSERT INTO ops.sync_state (target, watermark, last_synced_at, last_rows, last_status, last_message)
                VALUES (%s, %s, now(), %s, %s, %s)
                ON CONFLICT (target) DO UPDATE SET
                    watermark = COALESCE(EXCLUDED.watermark, ops.sync_state.watermark),
                    last_synced_at = now(), last_rows = EXCLUDED.last_rows,
                    last_status = EXCLUDED.last_status, last_message = EXCLUDED.last_message
                """,
                (target_table(), watermark, rows, status, message),
            )
            conn.execute(
                "INSERT INTO ops.pipeline_events (doc_id, stage, status, message, duration_ms) "
                "VALUES (NULL, 'databricks', %s, %s, %s)",
                (status, message, elapsed_ms),
            )


def status() -> dict:
    with pool.connection() as conn:
        last = conn.execute("SELECT * FROM ops.sync_state WHERE target = %s", (target_table(),)).fetchone()
    return {"configured": configured(), "target": target_table(),
            "workspace_url": settings.databricks_host or None, "last": last}


def sync(full_refresh: bool = False) -> dict:
    global _last_run, _ddl_done
    if not configured():
        raise DatabricksError("Databricks is not configured on this server")
    if not _lock.acquire(blocking=False):
        raise DatabricksError("A sync is already running")
    try:
        if time.monotonic() - _last_run < COOLDOWN_SECONDS:
            raise DatabricksError(f"Please wait {COOLDOWN_SECONDS}s between syncs")
        _last_run = time.monotonic()
        t0 = time.perf_counter()

        with pool.connection() as conn:
            state = conn.execute("SELECT watermark FROM ops.sync_state WHERE target = %s",
                                 (target_table(),)).fetchone()
            since = None if full_refresh or not state else state["watermark"]
            rows = conn.execute(
                """
                SELECT h.*, p.therapeutic_area
                FROM gold.ae_case_history h LEFT JOIN gold.dim_product p USING (product_key)
                WHERE %(since)s::timestamptz IS NULL
                   OR h.valid_from > %(since)s::timestamptz - make_interval(secs => %(overlap)s)
                   OR h.valid_to   > %(since)s::timestamptz - make_interval(secs => %(overlap)s)
                ORDER BY h.case_id, h.version
                """,
                {"since": since, "overlap": OVERLAP_SECONDS},
            ).fetchall()

        stamps = [r[c] for r in rows for c in ("valid_from", "valid_to") if r[c] is not None]
        new_watermark = max(stamps) if stamps else since
        payload = json.dumps([{c: _jsonable(r[c]) for c, _ in COLUMNS} for r in rows])

        try:
            if not _ddl_done:
                for stmt in _ddl():
                    execute(stmt)
                _ddl_done = True
            metrics = {}
            if rows or full_refresh:
                resp = execute(_merge_sql(full_refresh),
                               [{"name": "payload", "value": payload, "type": "STRING"}])
                metrics = _merge_metrics(resp)
        except DatabricksError as exc:
            _record("error", f"Databricks sync failed: {exc}", 0, None, int((time.perf_counter() - t0) * 1000))
            raise

        elapsed = int((time.perf_counter() - t0) * 1000)
        mode = "full refresh" if full_refresh else "incremental"
        if rows or full_refresh:
            message = (f"{mode}: sent {len(rows)} Gold version rows -> MERGE inserted "
                       f"{metrics.get('num_inserted_rows', '?')}, updated {metrics.get('num_updated_rows', '?')}"
                       + (f", deleted {metrics.get('num_deleted_rows', '?')}" if full_refresh else "")
                       + f" in {target_table()}")
        else:
            message = "incremental: no changes since last watermark"
        _record("ok", message, len(rows), new_watermark, elapsed)
        return {"status": "ok", "mode": mode, "rows_sent": len(rows), "merge": metrics, "target": target_table(),
                "watermark": new_watermark, "elapsed_ms": elapsed, "message": message}
    finally:
        _lock.release()


def reset_watermark() -> None:
    with pool.connection() as conn:
        conn.execute("DELETE FROM ops.sync_state WHERE target = %s", (target_table(),))
