"""Gold: apply each Silver record to its case as a change (CDC).

* gold.ae_case_history  - SCD Type 2: a new version row per real change, old row closed.
* gold.ae_case          - SCD Type 1: current state, maintained with a SQL MERGE.

Change rules (what a follow-up report is allowed to change):
* seriousness criteria accumulate and seriousness is sticky (a case never silently
  becomes less serious);
* identity attributes (product, event, patient initials) are set by the first report
  and later only gap-filled;
* a late-arriving report (older received date than what we already have) only fills
  gaps — like SEQUENCE BY in Databricks APPLY CHANGES / AUTO CDC.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from psycopg import sql

from ..reference_data import PRODUCTS

ATTRS = [
    "suspect_drug", "drug_generic", "dose_text", "event_verbatim", "event_pt", "onset_date",
    "is_serious", "seriousness_criteria", "outcome", "patient_initials", "patient_age",
    "patient_sex", "reporter_type", "reporter_country",
]
IDENTITY_ATTRS = {"suspect_drug", "drug_generic", "event_verbatim", "event_pt", "patient_initials"}

_HIST_COLS = [
    "case_id", "version", "product_key", *ATTRS, "first_received", "last_received",
    "row_hash", "changed_fields", "source_doc_id", "valid_from", "valid_to", "is_current",
]
_INSERT_HISTORY = sql.SQL("INSERT INTO gold.ae_case_history ({}) VALUES ({})").format(
    sql.SQL(", ").join(map(sql.Identifier, _HIST_COLS)),
    sql.SQL(", ").join(sql.Placeholder(c) for c in _HIST_COLS),
)

_CASE_COLS = ["version", "product_key", *ATTRS, "first_received", "last_received", "last_updated"]
_MERGE_CASE = sql.SQL(
    """
    MERGE INTO gold.ae_case AS t
    USING (SELECT %(case_id)s::text AS case_id) AS s
       ON t.case_id = s.case_id
    WHEN MATCHED THEN
        UPDATE SET {updates},
                   source_doc_ids = array_append(t.source_doc_ids, %(source_doc_id)s::bigint)
    WHEN NOT MATCHED THEN
        INSERT (case_id, {cols}, source_doc_ids)
        VALUES (%(case_id)s, {vals}, ARRAY[%(source_doc_id)s::bigint])
    """
).format(
    updates=sql.SQL(", ").join(
        sql.SQL("{} = {}").format(sql.Identifier(c), sql.Placeholder(c)) for c in _CASE_COLS
    ),
    cols=sql.SQL(", ").join(map(sql.Identifier, _CASE_COLS)),
    vals=sql.SQL(", ").join(sql.Placeholder(c) for c in _CASE_COLS),
)


def row_hash(state: dict) -> str:
    payload = json.dumps({a: state[a] for a in ATTRS}, default=str, sort_keys=True)
    return hashlib.md5(payload.encode()).hexdigest()


def merge_state(current: dict | None, record: dict, is_late: bool) -> dict:
    """Combine the current case state with a new (possibly partial) report."""
    state = {a: (current[a] if current else None) for a in ATTRS}
    for attr in ATTRS:
        new = record.get(attr)
        if new is None or new == "" or new == [] or (attr == "outcome" and new == "Unknown"):
            continue  # partial follow-ups: silence means "no new information"
        if attr == "seriousness_criteria":
            state[attr] = sorted(set(state[attr] or []) | set(new))
        elif attr == "is_serious":
            state[attr] = bool(state[attr]) or bool(new)
        elif state[attr] is None or state[attr] == "Unknown":
            state[attr] = new  # always fill a gap
        elif not is_late and attr not in IDENTITY_ATTRS:
            state[attr] = new  # newer information wins
    state["seriousness_criteria"] = sorted(state["seriousness_criteria"] or [])
    if state["seriousness_criteria"]:
        state["is_serious"] = True
    if state["outcome"] is None:
        state["outcome"] = "Unknown"
    return state


def apply(conn, record: dict, doc_id: int) -> dict:
    """Apply one validated Silver record to Gold. Must run inside a transaction."""
    case_id = record["case_id"]
    # Row lock: two reports for the same case are applied one after the other.
    current = conn.execute(
        "SELECT * FROM gold.ae_case_history WHERE case_id = %s AND is_current FOR UPDATE",
        (case_id,),
    ).fetchone()

    received = record.get("received_date")
    is_late = bool(current and received and current["last_received"]
                   and received < current["last_received"])
    state = merge_state(current, record, is_late)
    new_hash = row_hash(state)

    if current and current["row_hash"] == new_hash:
        return {"status": "no_change", "version": current["version"], "changed_fields": [],
                "is_late": is_late}

    changed = [a for a in ATTRS if current and current[a] != state[a]]
    version = current["version"] + 1 if current else 1
    known_dates = [d for d in ((current or {}).get("first_received"), received) if d]
    latest_dates = [d for d in ((current or {}).get("last_received"), received) if d]
    now = datetime.now(timezone.utc)

    params = {
        **state,
        "case_id": case_id,
        "version": version,
        "product_key": _product_key(conn, state["suspect_drug"]),
        "first_received": min(known_dates) if known_dates else None,
        "last_received": max(latest_dates) if latest_dates else None,
        "row_hash": new_hash,
        "changed_fields": changed,
        "source_doc_id": doc_id,
        "valid_from": now,
        "valid_to": None,
        "is_current": True,
        "last_updated": now,
    }
    if current:  # close the old version: valid_to of v(n) == valid_from of v(n+1), no gaps
        conn.execute(
            "UPDATE gold.ae_case_history SET valid_to = %s, is_current = false "
            "WHERE case_id = %s AND is_current",
            (now, case_id),
        )
    conn.execute(_INSERT_HISTORY, params)
    conn.execute(_MERGE_CASE, params)
    return {"status": "created" if version == 1 else "updated", "version": version,
            "changed_fields": changed, "is_late": is_late}


def _product_key(conn, product: str | None) -> int | None:
    if not product:
        return None
    info = PRODUCTS.get(product, {})
    return conn.execute(
        """
        INSERT INTO gold.dim_product (product_name, generic_name, therapeutic_area)
        VALUES (%s, %s, %s)
        ON CONFLICT (product_name) DO UPDATE
           SET generic_name = EXCLUDED.generic_name, therapeutic_area = EXCLUDED.therapeutic_area
        RETURNING product_key
        """,
        (product, info.get("generic"), info.get("area")),
    ).fetchone()["product_key"]
